import math
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Dict, List, Optional

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsMapLayer,
    QgsMapSettings,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProject,
    QgsRectangle,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import Qt, QThread
from qgis.PyQt.QtGui import QImageReader

from qtiles.features.export.domain.constants import TILES_SUBDIRECTORY
from qtiles.features.export.infrastructure.export_layers import (
    xyz_layers_already_locked,
)
from qtiles.features.export.infrastructure.restrictions import (
    OpenStreetMapRestriction,
)
from qtiles.features.tile_grid.domain.inventory import TileBlock, TileInventory
from qtiles.platform.qgis.processing import (
    finish_processing_run,
    supports_background_execution,
)
from qtiles.plugin.logging import logger

_ALGORITHM = "native:tilesxyzdirectory"
_MAX_TILES = 4096  # Native Processing builds its whole inventory in memory.
_SIMPLE_SYMBOL_LAYERS = {"SimpleFill", "SimpleLine", "SimpleMarker"}


def processing_directory_available() -> bool:
    """Check the registered native provider, without loading Python Processing."""
    return (
        QgsApplication.processingRegistry().algorithmById(_ALGORITHM)
        is not None
    )


def _native_blocks_match(
    inventory: TileInventory, extent: QgsRectangle, project: QgsProject
) -> bool:
    # Processing quantizes the extent after visiting the project CRS. At a
    # snapped tile edge that can select a different row or column than QTiles.
    geographic = QgsCoordinateReferenceSystem.fromEpsgId(4326)
    to_project = QgsCoordinateTransform(geographic, project.crs(), project)
    from_project = QgsCoordinateTransform(project.crs(), geographic, project)
    try:
        bounds = from_project.transformBoundingBox(
            to_project.transformBoundingBox(extent)
        )
    except QgsCsException:
        return False
    if not (
        -180 <= bounds.xMinimum() <= bounds.xMaximum() <= 180
        and -90 < bounds.yMinimum() <= bounds.yMaximum() < 90
    ):
        return False

    def row(latitude: float, width: int) -> int:
        return math.floor(
            (1 - math.asinh(math.tan(math.radians(latitude))) / math.pi)
            / 2
            * width
        )

    for block in inventory.blocks:
        width = 1 << block.z
        native = TileBlock(
            block.z,
            math.floor((bounds.xMinimum() + 180) / 360 * width),
            row(bounds.yMaximum(), width),
            math.floor((bounds.xMaximum() + 180) / 360 * width),
            row(bounds.yMinimum(), width),
        )
        if block != native:
            return False
    return True


def _compatible_layers(
    layers: List[QgsMapLayer], project: QgsProject, settings: QgsMapSettings
) -> bool:
    tree = project.layerTreeRoot()
    visible = {
        node.layerId() for node in tree.findLayers() if node.isVisible()
    }
    ordered = [
        layer.id() for layer in tree.layerOrder() if layer.id() in visible
    ]
    if ordered != [layer.id() for layer in layers]:
        return False
    defaults = QgsMapSettings()
    if (
        settings.layerStyleOverrides()
        or settings.isTemporal()
        or settings.clippingRegions()
        or settings.zRange() != defaults.zRange()
        or settings.magnificationFactor() != 1
        or settings.testFlag(Qgis.MapSettingsFlag.UseAdvancedEffects)
        != defaults.testFlag(Qgis.MapSettingsFlag.UseAdvancedEffects)
        or settings.simplifyMethod().simplifyHints()
        != defaults.simplifyMethod().simplifyHints()
    ):
        return False
    restriction = OpenStreetMapRestriction()
    for layer in layers:
        if restriction.is_openstreetmap_layer(layer):
            return False  # The two exporters enforce different OSM limits.
        if isinstance(layer, QgsVectorLayer):
            renderer = layer.renderer()
            # Native Processing doesn't set RenderMapTile. Avoid delegating
            # symbology that needs the tile renderer's clipping behavior.
            if (
                layer.isEditable()
                or layer.selectedFeatureCount()
                or layer.labelsEnabled()
                or layer.diagramsEnabled()
                or not isinstance(renderer, QgsSingleSymbolRenderer)
                or renderer.symbol().canCauseArtifactsBetweenAdjacentTiles()
                or renderer.symbol().hasDataDefinedProperties()
                or any(
                    symbol_layer.layerType() not in _SIMPLE_SYMBOL_LAYERS
                    for symbol_layer in renderer.symbol().symbolLayers()
                )
            ):
                return False
        elif layer.type() != Qgis.LayerType.Raster:
            return False
    return True


class ProcessingDirectoryExport:
    """Run the native JPEG directory algorithm in the existing export worker."""

    @classmethod
    def prepare(
        cls,
        project: QgsProject,
        settings: QgsMapSettings,
        layers: List[QgsMapLayer],
        inventory: TileInventory,
        extent: QgsRectangle,
        quality: int,
        min_zoom: int,
        max_zoom: int,
        metatile_size: int,
        destination: Path,
    ) -> Optional["ProcessingDirectoryExport"]:
        """Prepare on the GUI thread, or leave the export on the QTiles path."""
        if (
            not processing_directory_available()
            or not 1 <= quality <= 100
            or settings.backgroundColor().alpha() != 255
            or settings.extentBuffer() != 0
            or settings.customRenderingFlags()
            or not 2 <= len(inventory) <= _MAX_TILES
            or tuple(block.z for block in inventory.blocks)
            != tuple(range(min_zoom, max_zoom + 1))
            or not xyz_layers_already_locked(layers, min_zoom, max_zoom)
            or not _compatible_layers(layers, project, settings)
            or not _native_blocks_match(inventory, extent, project)
        ):
            return None
        blocks = inventory.metatiles(metatile_size)
        next(blocks)
        if next(blocks, None) is None:
            return None  # No independent render job to run in parallel.

        result = None
        try:
            algorithm = (
                QgsApplication.processingRegistry().createAlgorithmById(
                    _ALGORITHM
                )
            )
            if algorithm is None or not supports_background_execution(
                algorithm
            ):
                return None
            result = cls(
                algorithm,
                project,
                settings,
                inventory,
                extent,
                quality,
                min_zoom,
                max_zoom,
                metatile_size,
                destination,
            )
            ok, _ = algorithm.checkParameterValues(
                result._parameters, result._context
            )
            if ok and algorithm.prepare(
                result._parameters, result._context, result._feedback
            ):
                return result
        except (OSError, QgsProcessingException) as error:
            logger.debug("Could not prepare a Processing export: %s", error)
        if result is not None:
            result._staging.cleanup()
        return None

    def __init__(
        self,
        algorithm: QgsProcessingAlgorithm,
        project: QgsProject,
        settings: QgsMapSettings,
        inventory: TileInventory,
        extent: QgsRectangle,
        quality: int,
        min_zoom: int,
        max_zoom: int,
        metatile_size: int,
        destination: Path,
    ) -> None:
        self._algorithm = algorithm
        self._inventory = inventory
        self._tile_size = settings.outputSize()
        self._staging = TemporaryDirectory(
            prefix=".qtiles-", dir=str(destination.parent)
        )
        self._stage_root = Path(self._staging.name) / "tileset"
        self._stage = self._stage_root / TILES_SUBDIRECTORY
        self._context = QgsProcessingContext()
        self._context.setProject(project)
        self._context.setTransformContext(settings.transformContext())
        self._context.setEllipsoid(settings.ellipsoid())
        self._context.setExpressionContext(settings.expressionContext())
        # Limit native concurrency by the size of each ARGB render surface.
        side = (
            max(self._tile_size.width(), self._tile_size.height())
            * metatile_size
        )
        memory_threads = max(1, (64 * 1024**2) // (side * side * 4))
        self._context.setMaximumThreads(
            min(4, memory_threads, max(1, QThread.idealThreadCount()))
        )
        self._feedback = QgsProcessingFeedback(False)
        self._parameters: Dict[Optional[str], object] = {
            "EXTENT": f"{extent.xMinimum()},{extent.xMaximum()},{extent.yMinimum()},{extent.yMaximum()} [EPSG:4326]",
            "ZOOM_MIN": min_zoom,
            "ZOOM_MAX": max_zoom,
            "DPI": settings.outputDpi(),
            "TILE_FORMAT": 1,
            "QUALITY": quality,
            "TILE_WIDTH": self._tile_size.width(),
            "TILE_HEIGHT": self._tile_size.height(),
            "ANTIALIAS": settings.testFlag(Qgis.MapSettingsFlag.Antialiasing),
            "BACKGROUND_COLOR": settings.backgroundColor(),
            "METATILESIZE": metatile_size,
            "TMS_CONVENTION": inventory.tms,
            "OUTPUT_DIRECTORY": str(self._stage),
        }
        self._executed = False
        self._success = False

    def move_feedback_to(self, worker: QThread) -> None:
        """Keep native renderer completion callbacks in the worker event loop."""
        self._feedback.moveToThread(worker)

    def release_worker_resources(self) -> None:
        """Return feedback even when output preparation failed before run()."""
        self._feedback.moveToThread(self._context.thread())
        self._staging.cleanup()

    def run(
        self,
        destination: Path,
        on_progress: Callable[[int], None],
        stopped: Callable[[], bool],
    ) -> bool:
        """Run and validate staged tiles before moving them into the destination."""

        def progress_changed(percent: float) -> None:
            # A pre-cancelled algorithm can enter an empty event loop with no
            # metatile left to signal completion. Cancel after rendering starts.
            if stopped():
                self._feedback.cancel()
            else:
                on_progress(min(99, int(percent)))

        try:
            if stopped():
                return False

            self._feedback.progressChanged.connect(
                progress_changed, Qt.ConnectionType.DirectConnection
            )
            self._executed = True
            result = self._algorithm.runPrepared(
                self._parameters, self._context, self._feedback
            )
            if stopped() or self._feedback.isCanceled():
                return False
            self._success = bool(result.get("OUTPUT_DIRECTORY"))
            if not self._success or not self._validate_tiles(stopped):
                return False
            if stopped():
                return False
            if destination.exists():
                return False
            self._stage_root.rename(destination)
            on_progress(100)
            return True
        finally:
            if self._executed:
                self._feedback.progressChanged.disconnect(progress_changed)

    def _validate_tiles(self, stopped: Callable[[], bool]) -> bool:
        # The native algorithm does not check the result of QImage::save().
        # Confirm every expected address and reject backends yielding extra tiles.
        for tile in self._inventory:
            if stopped():
                return False
            path = self._stage / str(tile.z) / str(tile.x) / f"{tile.y}.jpg"
            if QImageReader(str(path)).size() != self._tile_size:
                return False
        return sum(1 for _ in self._stage.rglob("*.jpg")) == len(
            self._inventory
        )

    def finish(self) -> None:
        """Release native Processing context results on the GUI thread."""
        if self._executed:
            finish_processing_run(
                self._algorithm, self._context, self._feedback, self._success
            )
            self._executed = False
