from pathlib import Path
from threading import Event
from typing import Callable, List, Optional

from qgis.core import (
    QgsMapLayer,
    QgsMapSettings,
    QgsProcessingException,
    QgsProject,
)
from qgis.PyQt.QtCore import (
    QCoreApplication,
    QThread,
)

from qtiles.features.export.domain.constants import (
    MAX_METATILE_PIXELS,
    MAX_METATILE_SIZE,
)
from qtiles.features.export.domain.formats import (
    TilesWriterMode,
)
from qtiles.features.export.infrastructure.options import ExportOptions
from qtiles.features.export.infrastructure.output import staged_output
from qtiles.features.export.infrastructure.processing_export import (
    ProcessingDirectoryExport,
)
from qtiles.features.export.infrastructure.rendering import MetatileRenderer
from qtiles.features.export.infrastructure.restrictions import (
    OpenStreetMapRestriction,
)
from qtiles.features.export.infrastructure.writers.save_tiles_options import (
    SaveTilesOptions,
)
from qtiles.features.export.infrastructure.writers.tiles_artifacts_writer import (
    TilesetArtifactsWriter,
)
from qtiles.features.export.infrastructure.writers.tiles_writer_factory import (
    TilesWriterFactory,
)
from qtiles.features.tile_grid.domain.inventory import (
    TileInventory,
)
from qtiles.plugin.logging import logger
from qtiles.shared.exceptions import TileGenerationWarning


class _Cancelled(Exception):
    pass


class TileGeneration:
    """Prepare layer snapshots on the GUI thread and run one export."""

    def __init__(
        self,
        tiles: TileInventory,
        layers: List[QgsMapLayer],
        options: ExportOptions,
        set_range: Callable[[str, int], None],
        advance: Callable[[], None],
    ) -> None:
        self._set_range = set_range
        self._advance = advance
        self._stop = Event()
        self.interrupted = False
        self.tiles = tiles
        self.options = options
        self._tile_size = options.tile_size
        self._metatile_size = max(
            1,
            min(
                options.metatile_size,
                MAX_METATILE_SIZE,
                MAX_METATILE_PIXELS // options.tile_size,
            ),
        )
        self.quality = (
            -1 if options.image_format.lower() == "png" else options.quality
        )
        osm = OpenStreetMapRestriction()
        self._includes_openstreetmap = any(
            osm.is_openstreetmap_layer(layer)
            or any(
                "openstreetmap" in right.casefold()
                for right in layer.metadata().rights()
            )
            for layer in layers
        )
        self.writer = None
        self.warning: Optional[TileGenerationWarning] = None
        self._processing: Optional[ProcessingDirectoryExport] = None
        self.used_processing = False

        project = QgsProject.instance()
        if project is None:
            raise RuntimeError("QGIS project is unavailable")
        self._renderer = MetatileRenderer(project, layers, options)
        if (
            options.prefer_processing
            and options.writer_mode.is_directory
            and options.image_format.lower() == "jpg"
            and not options.clip_to_extent
            and options.polygon is None
            and self._metatile_size > 1
        ):
            self._processing = ProcessingDirectoryExport.prepare(
                project,
                self._renderer.render_settings,
                layers,
                tiles,
                options.extent,
                options.quality,
                options.min_zoom,
                options.max_zoom,
                self._metatile_size,
                options.target,
            )

    def move_feedback_to(self, worker: QThread) -> None:
        if self._processing is not None:
            self._processing.move_feedback_to(worker)

    def run(self) -> None:
        try:
            options = self.options
            if options.writer_mode is TilesWriterMode.WEB:
                self._generate(options.output_path)
            else:
                with staged_output(
                    options.target, directory=options.writer_mode.is_directory
                ) as path:
                    self._generate(path)
        except _Cancelled:
            self.interrupted = True
        finally:
            if self._processing is not None:
                try:
                    self._processing.release_worker_resources()
                except OSError:
                    logger.warning(
                        "Could not remove Processing staging directory",
                        exc_info=True,
                    )

    def _generate(self, path: Path) -> None:
        try:
            self._run_generation(path)
        except TileGenerationWarning as warning:
            self.warning = warning
        except BaseException:
            self._cancel_writer()
            raise
        finally:
            self.writer = None
        if self.interrupted or self._stop.is_set():
            raise _Cancelled

    def _run_generation(self, path: Path) -> None:
        options = self.options
        overview_map_settings = QgsMapSettings(self._renderer.render_settings)

        save_options = SaveTilesOptions(
            output_path=path,
            root_dir=options.root_dir,
            image_format=options.image_format,
            quality=self.quality,
            min_zoom=options.min_zoom,
            max_zoom=options.max_zoom,
            extent=options.extent,
            compression=options.mbtiles_compression,
            tms_convention=options.tms_convention,
            write_mapurl=options.map_url,
            write_overview=options.overview,
            viewer_mode=options.viewer_mode,
            write_json_metadata=options.json_file,
            overview_map_settings=overview_map_settings,
            writer_mode=options.writer_mode,
            tile_count=len(self.tiles),
            metatile_size=self._metatile_size,
            clip_to_extent=options.clip_to_extent,
            render_outside_tiles=options.render_outside_tiles,
            geographic_polygon=options.geographic_polygon,
            viewer_controls=options.viewer_controls,
            includes_openstreetmap=self._includes_openstreetmap,
        )

        if self._processing is not None:
            self._set_range(
                QCoreApplication.translate("TilingThread", "Rendering: %p%"),
                100,
            )
            progress = 0

            def set_progress(value: int) -> None:
                nonlocal progress
                while progress < value:
                    progress += 1
                    self._advance()

            try:
                self.used_processing = self._processing.run(
                    path / options.root_dir, set_progress, self._stop.is_set
                )
            except (OSError, QgsProcessingException) as error:
                logger.debug(
                    "Native tile export failed; using QTiles: %s", error
                )

        if not self.used_processing and not self._stop.is_set():
            self._write_tiles(save_options)
            if self.interrupted:
                self._cancel_writer()

        if self._stop.is_set():
            self.interrupted = True
            return

        save_options.used_processing = self.used_processing
        if options.writer_mode is not TilesWriterMode.WEB:
            TilesetArtifactsWriter(save_options).write()
        self.interrupted = self._stop.is_set()

    def _write_tiles(self, save_options: SaveTilesOptions) -> None:
        self.writer = TilesWriterFactory.create(
            self.options.writer_mode, save_options
        )
        total = len(self.tiles)
        # Qt progress ranges are signed 32-bit integers, unlike XYZ counts.
        progress_maximum = min(total, 1_000_000)
        self._set_range(
            QCoreApplication.translate(
                "TilingThread", "Rendering: %v from %m (%p%)"
            )
            if total == progress_maximum
            else QCoreApplication.translate("TilingThread", "Rendering: %p%"),
            progress_maximum,
        )
        progress_value = 0
        written = 0
        for block in self.tiles.metatiles(self._metatile_size):
            if self._stop.is_set():
                self.interrupted = True
                return

            image = self._renderer.render(block)
            for tile in block.tiles(self.tiles.tms):
                if self._stop.is_set():
                    self.interrupted = True
                    return
                # TMS reverses output row numbering, not the raster orientation.
                row = (1 << tile.z) - 1 - tile.y if self.tiles.tms else tile.y
                tile_image = image.copy(
                    (tile.x - block.left) * self._tile_size,
                    (row - block.top) * self._tile_size,
                    self._tile_size,
                    self._tile_size,
                )
                if tile_image.isNull():
                    raise MemoryError("Could not allocate the tile image")
                self.writer.write_tile(
                    tile, tile_image, self.options.image_format, self.quality
                )
                written += 1
                value = written * progress_maximum // total
                if value != progress_value:
                    self._advance()
                    progress_value = value
            del image

        if self._stop.is_set():
            self.interrupted = True
            return

        self.writer.finalize()

    def finish_processing(self) -> None:
        """Finish the native algorithm from the GUI thread after the worker exits."""
        if self._processing is not None:
            self._processing.finish()
            self._processing = None

    def request_stop(self) -> None:
        self._stop.set()

    def _cancel_writer(self) -> None:
        """
        Cancels the active writer and releases its resources.

        :returns: None
        """
        if self.writer is None:
            return

        try:
            self.writer.cancel()
        except Exception:
            logger.exception("Failed to cancel tiles writer.")
