import math
from typing import Dict, List, Optional, Tuple

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsMapLayer,
    QgsMapLayerStore,
    QgsMapRendererSequentialJob,
    QgsMapSettings,
    QgsPalLayerSettings,
    QgsProject,
    QgsRectangle,
    QgsSingleSymbolRenderer,
    QgsTextBackgroundSettings,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.gui import QgsMapCanvas
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QEvent, QObject, QSizeF, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase, QImage

from qtiles.features.tile_grid.domain.inventory import (
    MAX_LATITUDE,
    WORLD_WIDTH,
    Bounds,
    SnappedEdges,
    TileBlock,
    TileInventory,
    build_inventory,
    index_range,
    intersect_blocks,
    tile_bounds,
)
from qtiles.features.tile_grid.infrastructure.coverage import (
    PolygonInventoryTask,
)
from qtiles.features.tile_grid.infrastructure.extent import (
    compute_target_extent,
)
from qtiles.features.tile_grid.infrastructure.polygon import (
    block_rectangle,
    filter_polygon_inventory,
    geographic_polygon,
    same_polygon,
)
from qtiles.features.tile_grid.infrastructure.source import (
    ReferenceZoom,
    nearest_zoom,
    reference_zoom,
    source_resolution,
    xyz_resolution_at_96_dpi,
)
from qtiles.features.tile_grid.presentation.snapping import (
    ExtentSnapTargets,
    rectangle_bounds,
)
from qtiles.plugin.logging import logger

from .grid_canvas_item import GridCanvasItem
from .grid_lines import (
    GridLine,
    clip_lines,
    clip_polygon_lines,
    visible_lines,
)

PREVIEW_LAYER_PROPERTY = "qtiles_preview_layer"
PREVIEW_COLOR = "#e66400"
WEB_MERCATOR_WORLD_WIDTH = WORLD_WIDTH
DETAIL_THRESHOLD_PX = 20
DETAIL_HIDE_PX = 18
PREVIEW_DELAY_MS = 40


class TileGridRenderer(QObject):
    """Separate compact export ranges from viewport-only grid and labeling.

    Only the single label level creates polygons, restricted to the visible
    area. Continuous unique grid lines use a canvas item, while a private QGIS
    vector layer supplies native PAL collision avoidance and text rendering.

    :param canvas: Canvas to preview without changing project-owned layers.
    :param parent: Owner responsible for calling :meth:`unload` on shutdown.
    """

    changed = pyqtSignal()  # pyright: ignore[reportCallIssue]

    def __init__(
        self, canvas: QgsMapCanvas, parent: Optional[QObject] = None
    ) -> None:
        super().__init__(parent)
        self._canvas = canvas
        self._store = QgsMapLayerStore(self)
        self._grid_item = GridCanvasItem(canvas)
        self._extent: Optional[QgsRectangle] = None
        self._polygon: Optional[QgsGeometry] = None
        self._polygon_draft: Optional[QgsGeometry] = None
        self._polygon_task: Optional[PolygonInventoryTask] = None
        self._snapped_edges = SnappedEdges.NONE
        self._min_zoom = 0
        self._max_zoom = 0
        self._render_outside = False
        self._clip_to_extent = False
        self._grid_visible = True
        self._labels_visible = False
        self._label_expression: Optional[str] = None
        self._tms_labels = False
        self._unloaded = False
        self._ready = False
        self._error = ""
        self._inventory = TileInventory(())
        self._display_levels: Tuple[int, ...] = ()
        self._label_zoom: Optional[int] = None
        self._reference: Optional[ReferenceZoom] = None
        self._map_resolution: Optional[float] = None
        self._resolution_key: Optional[Tuple[object, ...]] = None
        self._source_resolution: Optional[float] = None
        self._label_key: Optional[Tuple[object, ...]] = None
        self._label_frame_key: Optional[Tuple[object, ...]] = None
        self._label_job: Optional[QgsMapRendererSequentialJob] = None
        self._label_job_key: Optional[Tuple[object, ...]] = None
        self._preview_key: Optional[Tuple[object, ...]] = None
        self._generation = 0
        self._source_layers: List[QgsMapLayer] = []
        self._label_layer = self._create_label_layer()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_DELAY_MS)
        self._timer.timeout.connect(self._update_preview)
        canvas.layersChanged.connect(self._on_layers_changed)
        canvas.extentsChanged.connect(self._schedule_preview)
        canvas.rotationChanged.connect(self._schedule_preview)
        canvas.destinationCrsChanged.connect(self._invalidate_preview)
        canvas.transformContextChanged.connect(self._rebuild_inventory)
        canvas.themeChanged.connect(self._on_theme_changed)
        canvas.viewport().installEventFilter(self)
        self._sync_source_layers()

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def error(self) -> str:
        return self._error

    @property
    def calculating(self) -> bool:
        return self._polygon_task is not None

    @property
    def tile_count(self) -> int:
        return len(self._inventory)

    @property
    def counts_by_zoom(self) -> Dict[int, int]:
        counts = dict.fromkeys(range(self._min_zoom, self._max_zoom + 1), 0)
        counts.update(self._inventory.counts_by_zoom)
        return counts

    @property
    def preview_available(self) -> bool:
        return not bool(self._canvas.theme())

    def visible_grid_lines(self) -> Tuple[GridLine, ...]:
        """Return the tile boundaries drawn on the canvas."""
        if (
            not self._unloaded
            and self.preview_available
            and self._grid_visible
            and self._grid_item.isVisible()
        ):
            return self._grid_item.grid_lines
        return ()

    def extent_snap_targets(self) -> Optional[ExtentSnapTargets]:
        """Return the tile grid for the current view, even if it is hidden."""
        if self._unloaded or self._extent is None:
            return None
        try:
            settings = self._canvas.mapSettings()
            self.update_reference_zoom()
            if self._reference is None:
                return None
            geometry = self._grid_geometry(settings, self._reference.current)
            if geometry is not None:
                view, _, levels = geometry
                if levels:
                    return ExtentSnapTargets(levels[-1], view)
        except (QgsCsException, ValueError, OverflowError):
            pass
        return None

    @property
    def map_zoom(self) -> Optional[int]:
        """Return the canvas zoom independently of native XYZ source limits."""
        return (
            nearest_zoom(self._map_resolution)
            if self._map_resolution is not None
            else None
        )

    def zoom_map_to(self, zoom: int) -> None:
        """Change the canvas scale around its center, leaving export inputs alone."""
        self.update_reference_zoom()
        resolution = self._map_resolution
        if resolution is None or zoom == self.map_zoom:
            return
        target_resolution = WORLD_WIDTH / (256 * (1 << zoom))
        self._canvas.zoomByFactor(target_resolution / resolution)
        self.update_reference_zoom()

    def update_map_zoom_estimate(self) -> None:
        """Refresh the map zoom if the canvas has a usable projection and extent."""
        try:
            self.update_reference_zoom()
        except (QgsCsException, ValueError, OverflowError):
            pass

    def update_reference_zoom(self) -> None:
        """Refresh the cached map-level estimate independently of grid visibility."""
        self._map_resolution = None
        self._reference = None
        layers = self.source_layers()
        if not layers:
            return
        settings = QgsMapSettings(self._canvas.mapSettings())
        resolution_key = (
            rectangle_bounds(settings.visibleExtent()),
            settings.destinationCrs().toWkt(),
            settings.outputSize().width(),
            settings.outputSize().height(),
            settings.devicePixelRatio(),
            settings.outputDpi(),
            settings.transformContext(),
        )
        if resolution_key != self._resolution_key:
            self._source_resolution = source_resolution(settings)
            self._resolution_key = resolution_key
        if self._source_resolution is None:
            return
        self._reference = reference_zoom(
            settings, layers, self._source_resolution
        )
        self._map_resolution = xyz_resolution_at_96_dpi(
            settings, self._source_resolution
        )

    def source_layers(self) -> List[QgsMapLayer]:
        """Return user layers only; the label layer is never exported."""
        return [
            layer
            for layer in self._canvas.layers()
            if not layer.customProperty(PREVIEW_LAYER_PROPERTY, False)
        ]

    def set_parameters(
        self,
        extent: Optional[QgsRectangle],
        min_zoom: int,
        max_zoom: int,
        render_outside_tiles: bool,
        clip_to_extent: bool = False,
        *,
        snapped_edges: SnappedEdges = SnappedEdges.NONE,
        polygon: Optional[QgsGeometry] = None,
    ) -> None:
        """Update export ranges immediately and schedule a viewport preview.

        :param extent: WGS84 selection; None clears both preview and inventory.
        :param min_zoom: First allowed export/display level.
        :param max_zoom: Last allowed export/display level.
        :param render_outside_tiles: Ignore source layer extent filtering.
        :param clip_to_extent: Clip preview/export at the selected boundary.
        :param snapped_edges: Exclude tiles that only touch these edges.
        :param polygon: Optional selection geometry in EPSG:3857.
        """
        if self._unloaded:
            return
        polygon = polygon if extent is not None else None
        polygon_matches = same_polygon(polygon, self._polygon)
        inputs = (
            rectangle_bounds(extent) if extent is not None else None,
            min_zoom,
            max_zoom,
            render_outside_tiles,
            clip_to_extent,
            snapped_edges,
        )
        if (
            inputs
            == (
                rectangle_bounds(self._extent)
                if self._extent is not None
                else None,
                self._min_zoom,
                self._max_zoom,
                self._render_outside,
                self._clip_to_extent,
                self._snapped_edges,
            )
            and polygon_matches
        ):
            return
        self._extent = QgsRectangle(extent) if extent is not None else None
        self._polygon = (
            QgsGeometry(polygon)
            if polygon is not None and extent is not None
            else None
        )
        self._min_zoom, self._max_zoom = min_zoom, max_zoom
        self._render_outside = render_outside_tiles
        self._clip_to_extent = clip_to_extent
        self._snapped_edges = snapped_edges
        self._rebuild_inventory()

    def tiles(self, tms: bool = False) -> TileInventory:
        """Return an immutable replayable lazy snapshot for export.

        :param tms: Convert row indices lazily to south-origin identities.
        :raises RuntimeError: If current export inputs are invalid.
        """
        if not self._ready:
            raise RuntimeError("Tile inventory is not ready")
        return TileInventory(self._inventory.blocks, tms)

    def set_grid_visible(self, visible: bool) -> None:
        """Toggle the grid and its labels without changing export ranges."""
        if self._unloaded or visible == self._grid_visible:
            return
        self._grid_visible = visible
        if visible:
            self._schedule_preview()
        else:
            self._hide_preview()
        self.changed.emit()

    def set_labels_visible(self, visible: bool) -> None:
        """Set whether to draw labels when the grid is visible."""
        if self._unloaded or visible == self._labels_visible:
            return
        self._labels_visible = visible
        if self._grid_visible:
            if not visible:
                self._clear_labels()
            self._schedule_preview()
        self.changed.emit()

    def set_tms_labels(self, enabled: bool) -> None:
        """Switch label row convention without changing XYZ inventory."""
        if self._unloaded or enabled == self._tms_labels:
            return
        self._tms_labels = enabled
        self._invalidate_label_style()

    def set_label_expression(self, expression: Optional[str]) -> None:
        """Override label text with an expression using numeric z, x, y fields."""
        if self._unloaded or expression == self._label_expression:
            return
        self._label_expression = expression
        self._invalidate_label_style()

    def _invalidate_label_style(self) -> None:
        self._configure_labels(self._label_layer)
        self._label_frame_key = None
        self._cancel_label_job()
        self._schedule_preview()

    def clear(self) -> None:
        """Clear export ranges and preview objects."""
        self.set_parameters(
            None,
            self._min_zoom,
            self._max_zoom,
            self._render_outside,
            self._clip_to_extent,
        )

    def _source_bounds(self) -> Optional[List[Bounds]]:
        if self._render_outside:
            return None
        wgs84 = QgsCoordinateReferenceSystem.fromEpsgId(4326)
        project = QgsProject.instance()
        return [
            rectangle_bounds(
                QgsCoordinateTransform(layer.crs(), wgs84, project).transform(
                    layer.extent()
                )
            )
            for layer in self.source_layers()
        ]

    def _rebuild_inventory(self) -> None:
        if self._unloaded:
            return
        self._cancel_polygon_inventory()
        self._inventory = TileInventory(())
        self._ready = False
        self._error = ""
        try:
            if (
                self._extent is not None
                and self._extent.isFinite()
                and not self._extent.isEmpty()
            ):
                extent = compute_target_extent(self._extent)
                if not extent.isEmpty():
                    candidates = build_inventory(
                        rectangle_bounds(extent),
                        self._min_zoom,
                        self._max_zoom,
                        self._source_bounds(),
                        snapped_edges=self._snapped_edges,
                    )
                    if self._polygon is not None and len(candidates):
                        self._polygon_task = PolygonInventoryTask(
                            candidates,
                            self._polygon,
                            self._finish_polygon_inventory,
                        )
                        QgsApplication.taskManager().addTask(
                            self._polygon_task
                        )
                    else:
                        self._inventory = candidates
                self._ready = not self.calculating
        except Exception:
            self._cancel_polygon_inventory()
            logger.exception("Failed to calculate tile index ranges")
            self._error = self.tr(
                "Failed to calculate tile ranges. Check the extent and layer CRS."
            )
        self._inventory_updated()

    def _cancel_polygon_inventory(self) -> None:
        if self._polygon_task is not None:
            self._polygon_task.abandon()
            self._polygon_task = None

    def _finish_polygon_inventory(
        self, task: PolygonInventoryTask, success: bool
    ) -> None:
        if task is not self._polygon_task:
            return
        self._polygon_task = None
        if success and task.inventory is not None:
            self._inventory = task.inventory
            self._ready = True
        else:
            self._error = self.tr(
                "Failed to calculate tile ranges. Check the extent and layer CRS."
            )
        self._inventory_updated()

    def _inventory_updated(self) -> None:
        self._generation += 1
        if not self._ready or not self.tile_count:
            self._display_levels = ()
            self._hide_preview()
        self._invalidate_preview()
        self.changed.emit()

    def _invalidate_preview(self) -> None:
        self._preview_key = None
        self._schedule_preview()

    def _hide_preview(self) -> None:
        self._grid_item.hide()
        self._label_zoom = None
        self._clear_labels()

    def set_polygon_draft(self, polygon: Optional[QgsGeometry]) -> None:
        """Update the viewport preview without recounting the export pyramid."""
        if polygon is not None and not polygon.isGeosValid():
            return
        self._polygon_draft = polygon
        self._invalidate_preview()

    def _schedule_preview(self) -> None:
        if not self._unloaded and not self._timer.isActive():
            self._timer.start()

    def eventFilter(
        self, watched: Optional[QObject], event: Optional[QEvent]
    ) -> bool:
        if event is not None and event.type() == QEvent.Type.Resize:
            self._schedule_preview()
        return False

    def _levels(
        self,
        current: int,
        settings: QgsMapSettings,
        transform: QgsCoordinateTransform,
    ) -> Tuple[int, ...]:
        previous = set(self._display_levels)
        levels = []
        inverse = QgsCoordinateTransform(
            settings.destinationCrs(),
            QgsCoordinateReferenceSystem.fromEpsgId(3857),
            QgsProject.instance(),
        )
        center = settings.visibleExtent().center()
        if (
            settings.destinationCrs()
            == QgsCoordinateReferenceSystem.fromEpsgId(4326)
        ):
            center.setX(max(-180, min(180, center.x())))
            center.setY(max(-MAX_LATITUDE, min(MAX_LATITUDE, center.y())))
        center = inverse.transform(center)
        half = WORLD_WIDTH / 2
        center.setX(max(-half, min(half, center.x())))
        center.setY(max(-half, min(half, center.y())))
        for z in range(self._min_zoom, self._max_zoom + 1):
            step = WORLD_WIDTH / (1 << z)
            x = min((1 << z) - 1, math.floor((center.x() + half) / step))
            y = min((1 << z) - 1, math.floor((half - center.y()) / step))
            cell = transform.transformBoundingBox(
                QgsRectangle(
                    -WORLD_WIDTH / 2 + x * step,
                    WORLD_WIDTH / 2 - (y + 1) * step,
                    -WORLD_WIDTH / 2 + (x + 1) * step,
                    WORLD_WIDTH / 2 - y * step,
                )
            )
            pixels = min(cell.width(), cell.height()) / max(
                settings.mapUnitsPerPixel(), 1e-12
            )
            threshold = (
                DETAIL_HIDE_PX if z in previous else DETAIL_THRESHOLD_PX
            )
            if z <= current or pixels >= threshold:
                levels.append(z)
            else:
                break
        return tuple(levels)

    def _grid_geometry(
        self, settings: QgsMapSettings, zoom: int
    ) -> Optional[
        Tuple[QgsRectangle, QgsCoordinateTransform, Tuple[int, ...]]
    ]:
        mercator = QgsCoordinateReferenceSystem.fromEpsgId(3857)
        crs = settings.destinationCrs()
        project = QgsProject.instance()
        viewport = settings.visibleExtent()
        if crs == QgsCoordinateReferenceSystem.fromEpsgId(4326):
            viewport = viewport.intersect(
                QgsRectangle(-180, -MAX_LATITUDE, 180, MAX_LATITUDE)
            )
        if viewport.isEmpty():
            return None
        inverse = QgsCoordinateTransform(crs, mercator, project)
        half = WORLD_WIDTH / 2
        view = inverse.transformBoundingBox(viewport).intersect(
            QgsRectangle(-half, -half, half, half)
        )
        if view.isEmpty():
            return None
        transform = QgsCoordinateTransform(mercator, crs, project)
        return view, transform, self._levels(zoom, settings, transform)

    def _update_preview(self) -> None:
        if self._unloaded:
            return
        if (
            not self._grid_visible
            or not self.preview_available
            or (
                self._polygon_draft is None
                and (not self._ready or not self.tile_count)
            )
            or not self._source_layers
        ):
            self.update_map_zoom_estimate()
            self._hide_preview()
            self.changed.emit()
            return
        try:
            settings = QgsMapSettings(self._canvas.mapSettings())
            self.update_reference_zoom()
            reference = self._reference
            if reference is None:
                raise RuntimeError("Could not determine the reference zoom")
            geometry = self._grid_geometry(settings, reference.current)
            if geometry is None:
                self._hide_preview()
                return
            view, transform, levels = geometry
            self._update_grid_lines(
                view, reference, settings, transform, levels
            )
            self._grid_item.show()
            self._reference = reference
            self._label_zoom = (
                reference.labels
                if self._min_zoom <= reference.labels <= self._max_zoom
                else None
            )
            if self._polygon_draft is None:
                self._update_labels(view, settings)
            else:
                self._clear_labels()
            self.changed.emit()
        except (QgsCsException, ValueError, OverflowError):
            self._hide_preview()
            self.changed.emit()

    def _update_grid_lines(
        self,
        view: QgsRectangle,
        reference: ReferenceZoom,
        settings: QgsMapSettings,
        transform: QgsCoordinateTransform,
        levels: Tuple[int, ...],
    ) -> None:
        key = (
            self._generation,
            rectangle_bounds(view),
            rectangle_bounds(settings.visibleExtent()),
            settings.mapUnitsPerPixel(),
            settings.destinationCrs().toWkt(),
            settings.rotation(),
            settings.outputSize().width(),
            settings.outputSize().height(),
            settings.outputDpi(),
            settings.devicePixelRatio(),
            reference,
            levels,
        )
        if key != self._preview_key:
            inventory = self._inventory
            draft = self._polygon_draft
            if draft is not None:
                # Only the visible, drawable levels are visited during a drag.
                # Use the same coverage rules without recounting the pyramid.
                area = draft.boundingBox().intersect(view)
                inventory = TileInventory(())
                if not area.isEmpty() and levels:
                    to_wgs84 = QgsCoordinateTransform(
                        transform.sourceCrs(),
                        QgsCoordinateReferenceSystem.fromEpsgId(4326),
                        QgsProject.instance(),
                    )
                    candidates = build_inventory(
                        rectangle_bounds(to_wgs84.transformBoundingBox(area)),
                        levels[0],
                        levels[-1],
                        self._source_bounds(),
                    )
                    inventory = (
                        filter_polygon_inventory(
                            candidates, draft, lambda: False
                        )
                        or inventory
                    )
            lines = visible_lines(inventory, levels, view, reference.current)
            if self._clip_to_extent and self._extent is not None:
                polygon = draft if draft is not None else self._polygon
                if polygon is not None:
                    lines = clip_polygon_lines(lines, polygon)
                else:
                    clip = QgsCoordinateTransform(
                        QgsCoordinateReferenceSystem.fromEpsgId(4326),
                        QgsCoordinateReferenceSystem.fromEpsgId(3857),
                        QgsProject.instance(),
                    ).transformBoundingBox(compute_target_extent(self._extent))
                    lines = clip_lines(lines, clip)
            self._grid_item.set_lines(
                lines, reference.current, settings, transform
            )
            self._preview_key = key
        self._display_levels = levels

    def _create_label_layer(self) -> QgsVectorLayer:
        layer = QgsVectorLayer(
            "Polygon?crs=EPSG:4326&field=z:integer&field=x:integer&field=y:integer&index=yes",
            "QTiles visible labels",
            "memory",
        )
        layer.setCustomProperty(PREVIEW_LAYER_PROPERTY, True)
        layer.setCustomProperty("skipMemoryLayersCheck", 1)
        layer.setReadOnly(True)
        layer.setRenderer(
            QgsSingleSymbolRenderer(
                QgsFillSymbol.createSimple(
                    {"style": "no", "outline_style": "no"}
                )
            )
        )
        self._store.addMapLayer(layer)
        self._configure_labels(layer)
        return layer

    def _configure_labels(self, layer: QgsVectorLayer) -> None:
        settings = QgsPalLayerSettings()
        row = '(2 ^ "z" - 1 - "y")' if self._tms_labels else '"y"'
        settings.fieldName = (
            self._label_expression
            or f"concat('z: ', \"z\", char(10), 'x: ', \"x\", char(10), 'y: ', {row})"
        )
        settings.isExpression = True
        settings.multilineAlign = Qgis.LabelMultiLineAlignment.Left
        settings.placement = Qgis.LabelPlacement.OverPoint
        settings.centroidWhole = True
        settings.centroidInside = True
        settings.fitInPolygonOnly = True
        obstacles = settings.obstacleSettings()
        obstacles.setIsObstacle(False)
        settings.setObstacleSettings(obstacles)
        text_format = QgsTextFormat()
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        text_format.setFont(font)
        text_format.setSize(11)
        text_format.setSizeUnit(Qgis.RenderUnit.Pixels)
        text_format.setColor(QColor("#303030"))
        background = QgsTextBackgroundSettings()
        background.setEnabled(True)
        background.setType(QgsTextBackgroundSettings.ShapeType.ShapeRectangle)
        background.setSizeType(QgsTextBackgroundSettings.SizeType.SizeBuffer)
        background.setSizeUnit(Qgis.RenderUnit.Pixels)
        background.setSize(QSizeF(5, 4))
        background.setRadiiUnit(Qgis.RenderUnit.Pixels)
        background.setRadii(QSizeF(4, 4))
        background.setOpacity(0.75)
        background.setFillSymbol(
            QgsFillSymbol.createSimple(
                {"color": "255,255,255,255", "outline_style": "no"}
            )
        )
        text_format.setBackground(background)
        settings.setFormat(text_format)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        layer.setLabelsEnabled(True)

    def _update_label_features(self, view: QgsRectangle) -> None:
        z = self._label_zoom
        if not self._labels_visible or z is None or view.isEmpty():
            return
        transform = QgsCoordinateTransform(
            QgsCoordinateReferenceSystem.fromEpsgId(3857),
            QgsCoordinateReferenceSystem.fromEpsgId(4326),
            QgsProject.instance(),
        )
        geographic_view = transform.transformBoundingBox(view)
        selection = index_range(rectangle_bounds(geographic_view), z)
        blocks = []
        if selection is not None:
            for block in self._inventory.blocks:
                if block.z == z:
                    intersection = intersect_blocks(block, selection)
                    if intersection is not None:
                        blocks.append(intersection)
        clip_bounds = (
            rectangle_bounds(self._extent)
            if self._clip_to_extent and self._extent is not None
            else None
        )
        # PAL is only asked about visible cells where text could fit. The grid
        # stays independent; tiny source tiles must not allocate millions of
        # invisible labeling polygons when export Z is far outside map scale.
        settings = self._canvas.mapSettings()
        step = WORLD_WIDTH / (1 << z)
        mercator = QgsCoordinateReferenceSystem.fromEpsgId(3857)
        projected = QgsCoordinateTransform(
            mercator, settings.destinationCrs(), QgsProject.instance()
        )
        center = view.center()
        cell = projected.transformBoundingBox(
            QgsRectangle(
                center.x(), center.y(), center.x() + step, center.y() + step
            )
        )
        if (
            min(cell.width(), cell.height())
            / max(settings.mapUnitsPerPixel(), 1e-12)
            < 19
        ):
            blocks = []
        polygon = self._polygon if self._clip_to_extent else None
        key = (
            z,
            tuple(blocks),
            clip_bounds,
            self._generation if polygon is not None else None,
        )
        if key == self._label_key:
            return
        existing = {}
        iterator = self._label_layer.getFeatures()
        feature = QgsFeature()
        while iterator.nextFeature(feature):
            identity = tuple(int(feature[name]) for name in ("z", "x", "y"))
            existing[identity] = QgsFeature(feature)
        additions = []
        geometries = {}
        for tile in TileInventory(tuple(blocks)):
            rectangle = QgsRectangle(*tile_bounds(tile.z, tile.x, tile.y))
            if polygon is not None:
                geometry = polygon.intersection(
                    QgsGeometry.fromRect(
                        block_rectangle(
                            TileBlock(z, tile.x, tile.y, tile.x, tile.y)
                        )
                    )
                )
                if geometry.type() != Qgis.GeometryType.Polygon:
                    geometry.convertGeometryCollectionToSubclass(
                        Qgis.GeometryType.Polygon
                    )
                if (
                    geometry.isEmpty()
                    or geometry.type() != Qgis.GeometryType.Polygon
                ):
                    continue
                geometry = geographic_polygon(geometry)
            elif self._clip_to_extent and self._extent is not None:
                rectangle = rectangle.intersect(self._extent)
                if rectangle.isEmpty():
                    continue
                geometry = QgsGeometry.fromRect(rectangle)
            else:
                geometry = QgsGeometry.fromRect(rectangle)
            previous = existing.pop((tile.z, tile.x, tile.y), None)
            if previous is None:
                feature = QgsFeature(self._label_layer.fields())
                feature.setGeometry(geometry)
                feature.setAttributes([tile.z, tile.x, tile.y])
                additions.append(feature)
            elif previous.geometry().asWkb() != geometry.asWkb():
                geometries[previous.id()] = geometry
        provider = self._label_layer.dataProvider()
        if additions:
            success, _ = provider.addFeatures(additions)
            if not success:
                raise ValueError("Failed to prepare visible labels")
        if geometries and not provider.changeGeometryValues(geometries):
            raise ValueError("Failed to update visible labels")
        if existing and not provider.deleteFeatures(
            [feature.id() for feature in existing.values()]
        ):
            raise ValueError("Failed to remove obsolete visible labels")
        self._label_key = key
        if additions or geometries or existing:
            self._label_layer.updateExtents()

    def _update_labels(
        self, view: QgsRectangle, settings: QgsMapSettings
    ) -> None:
        if not self._labels_visible or self._label_zoom is None:
            self._clear_labels()
            return
        self._update_label_features(view)
        if not self._label_layer.featureCount():
            self._clear_labels()
            return
        key = (
            self._label_key,
            rectangle_bounds(settings.visibleExtent()),
            settings.destinationCrs().toWkt(),
            settings.transformContext(),
            settings.rotation(),
            settings.outputSize(),
            settings.outputDpi(),
            settings.devicePixelRatio(),
        )
        if self._label_job is not None:
            if key != self._label_job_key:
                self._cancel_label_job()
            return
        if key == self._label_frame_key:
            return

        # Keep the private layer out of the main canvas render. Intermediate
        # map frames can omit PAL labels, and a toggle must not re-render imagery.
        settings.setLayers([self._label_layer])
        settings.setLayerStyleOverrides({})
        settings.setOutputImageFormat(
            QImage.Format.Format_ARGB32_Premultiplied
        )
        settings.setBackgroundColor(QColor(Qt.GlobalColor.transparent))
        settings.setFlag(Qgis.MapSettingsFlag.DrawLabeling)
        settings.setFlag(Qgis.MapSettingsFlag.RenderPartialOutput, False)
        settings.setExpressionContext(self._canvas.createExpressionContext())
        job = QgsMapRendererSequentialJob(settings)
        job.setParent(self)
        self._label_job = job
        self._label_job_key = key
        job.finished.connect(self._finish_label_job)
        job.start()

    def _finish_label_job(self) -> None:
        job = self.sender()
        if (
            not isinstance(job, QgsMapRendererSequentialJob)
            or job is not self._label_job
        ):
            return
        self._label_job = None
        key = self._label_job_key
        self._label_job_key = None
        if key is not None:
            self._grid_item.set_labels(
                job.renderedImage(),
                job.mapSettings(),
                job.takeLabelingResults(),
            )
            self._label_frame_key = key
        else:
            self._schedule_preview()
        job.deleteLater()

    def _cancel_label_job(self) -> None:
        job = self._label_job
        if job is None or self._label_job_key is None:
            return
        self._label_job_key = None
        job.cancelWithoutBlocking()

    def _clear_labels(self) -> None:
        self._cancel_label_job()
        self._label_frame_key = None
        self._grid_item.clear_labels()

    def _on_layers_changed(self) -> None:
        if self._unloaded:
            return
        if self._sync_source_layers():
            self._rebuild_inventory()
        else:
            self._schedule_preview()

    def _sync_source_layers(self) -> bool:
        layers = self.source_layers()
        if layers == self._source_layers:
            return False
        self._disconnect_source_layers()
        self._source_layers = layers
        for layer in layers:
            layer.dataChanged.connect(self._rebuild_inventory)
            layer.dataSourceChanged.connect(self._rebuild_inventory)
            layer.crsChanged.connect(self._rebuild_inventory)
            layer.repaintRequested.connect(self._schedule_preview)
        return True

    def _disconnect_source_layers(self) -> None:
        for layer in self._source_layers:
            try:
                layer.dataChanged.disconnect(self._rebuild_inventory)
                layer.dataSourceChanged.disconnect(self._rebuild_inventory)
                layer.crsChanged.disconnect(self._rebuild_inventory)
                layer.repaintRequested.disconnect(self._schedule_preview)
            except RuntimeError:
                pass
        self._source_layers = []

    def _on_theme_changed(self, theme: str) -> None:
        self._hide_preview()
        self._on_layers_changed()
        self._invalidate_preview()
        self.changed.emit()

    def unload(self) -> None:
        """Release private layers, graphics and all canvas/source connections."""
        if self._unloaded:
            return
        self._unloaded = True
        self._cancel_polygon_inventory()
        self._timer.stop()
        self._canvas.layersChanged.disconnect(self._on_layers_changed)
        self._canvas.extentsChanged.disconnect(self._schedule_preview)
        self._canvas.rotationChanged.disconnect(self._schedule_preview)
        self._canvas.destinationCrsChanged.disconnect(self._invalidate_preview)
        self._canvas.transformContextChanged.disconnect(
            self._rebuild_inventory
        )
        self._canvas.themeChanged.disconnect(self._on_theme_changed)
        self._canvas.viewport().removeEventFilter(self)
        self._disconnect_source_layers()
        self._clear_labels()
        job = self._label_job
        if job is not None:
            job.finished.disconnect(self._finish_label_job)
            job.cancel()
            self._label_job = None
            job.deleteLater()
        self._store.removeAllMapLayers()
        self._canvas.scene().removeItem(self._grid_item)
        sip.delete(self._grid_item)
