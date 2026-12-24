import json
from html import escape
from typing import Any, Callable, Dict

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsMapRendererCustomPainterJob,
)
from qgis.PyQt.QtCore import QFile, QIODevice, Qt
from qgis.PyQt.QtGui import QImage, QPainter

from qtiles.features.export.domain.constants import TILES_SUBDIRECTORY
from qtiles.features.export.domain.formats import ViewerMode
from qtiles.features.export.infrastructure.writers import utils
from qtiles.features.export.infrastructure.writers.save_tiles_options import (
    SaveTilesOptions,
)
from qtiles.platform.qgis.localization import interface_language
from qtiles.plugin.logging import logger
from qtiles.shared.exceptions import TileGenerationError, TileGenerationWarning


class TilesetArtifactsWriter:
    """
    Writes auxiliary artifacts for a generated tile set.
    """

    def __init__(self, options: SaveTilesOptions):
        """
        Initializes the artifacts writer.

        :param options: Configuration options controlling which
                        auxiliary artifacts should be generated.
        :type options: SaveTilesOptions
        """
        self.__options = options
        self.__output_path = options.output_path
        self.__root_dir = options.root_dir

    def write(self) -> None:
        """
        Writes all auxiliary artifacts according to options.

        :returns: None
        """
        export_extent = self.__export_extent_geojson()
        has_warnings = not self.__try_write_artifact(
            lambda: self.__write_export_extent(export_extent)
        )

        if self.__options.write_json_metadata:
            has_warnings |= not self.__try_write_artifact(
                self.__write_json_metadata
            )
        if self.__options.write_overview:
            has_warnings |= not self.__try_write_artifact(
                self.__write_overview
            )
        if self.__options.write_mapurl:
            has_warnings |= not self.__try_write_artifact(self.__write_mapurl)
        if self.__options.viewer_mode is not ViewerMode.NONE:
            has_warnings |= not self.__try_write_artifact(
                lambda: self.__write_viewer(export_extent)
            )

        if has_warnings:
            # fmt: off
            raise TileGenerationWarning(
                log_message="Some auxiliary artifacts were not fully generated.",
                user_message=QgsApplication.translate(
                    "QTiles",
                    "Some auxiliary artifacts were not fully generated."
                ),
                detail=QgsApplication.translate(
                    "QTiles",
                    "One or more auxiliary artifacts could not be generated. Please check the log for details."
                ),
            )
            # fmt: on

    def __try_write_artifact(self, write_function: Callable[[], None]) -> bool:
        """
        Helper method to attempt writing an artifact and handle warnings.

        :param write_function: The function that performs the writing of the artifact.
        :returns: True if the artifact was written successfully, False if a warning occurred.
        """
        try:
            write_function()
            return True
        except TileGenerationWarning as warning:
            logger.warning(str(warning))
            return False

    def __write_overview(self) -> None:
        """
        Generates an overview image of the entire tile set.

        :returns: None
        """
        image_format = self.__options.image_format
        map_settings = self.__options.overview_map_settings

        image = QImage(map_settings.outputSize(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)

        dpm = round(map_settings.outputDpi() / 25.4 * 1000)
        image.setDotsPerMeterX(dpm)
        image.setDotsPerMeterY(dpm)

        painter = QPainter(image)
        job = QgsMapRendererCustomPainterJob(map_settings, painter)
        job.renderSynchronously()
        painter.end()

        if self.__output_path.is_dir():
            file_path = (
                self.__output_path
                / f"{self.__root_dir}.{image_format.lower()}"
            )
        else:
            base_name = self.__output_path.stem
            file_path = (
                self.__output_path.parent
                / f"{base_name}.{image_format.lower()}"
            )

        # fmt: off
        utils.ensure_operation_succeeded(
            image.save(str(file_path), image_format, self.__options.quality),
            log_message=f"Failed to save overview image: {file_path}",
            user_message=QgsApplication.translate(
                "QTiles", "Overview image was not generated."
            ),
            detail=QgsApplication.translate(
                "QTiles",
                "Could not save the overview image to '{path}'."
            ).format(path=file_path),
            warning=True,
        )
        # fmt: on

    def __write_mapurl(self) -> None:
        """
        Writes a .mapurl file describing the tile set.

        :returns: None
        """
        file_path = self.__output_path / f"{self.__root_dir}.mapurl"

        extent = self.__options.extent
        center_x = extent.center().x()
        center_y = extent.center().y()

        tile_server = "tms" if self.__options.tms_convention else "google"
        extension = self.__options.image_format.lower()

        try:
            with open(str(file_path), "w", encoding="utf-8") as mapurl:
                mapurl.write(
                    f"url={self.__root_dir}/{TILES_SUBDIRECTORY}/ZZZ/XXX/YYY.{extension}\n"
                )
                mapurl.write(f"minzoom={self.__options.min_zoom}\n")
                mapurl.write(f"maxzoom={self.__options.max_zoom}\n")
                mapurl.write(f"center={center_x} {center_y}\n")
                mapurl.write(f"type={tile_server}\n")
        except IOError as error:
            # fmt: off
            raise TileGenerationError(
                log_message=f"Failed to write .mapurl file: {file_path}",
                user_message=QgsApplication.translate(
                    "QTiles", ".mapurl file was not generated."
                ),
                detail=QgsApplication.translate(
                    "QTiles",
                    "Could not write the .mapurl file to '{path}'."
                ).format(path=file_path, error=str(error)),
            ) from error
            # fmt: on

    def __export_extent_geojson(self) -> Dict[str, Any]:
        options = self.__options
        extent = options.extent
        west, south = extent.xMinimum(), extent.yMinimum()
        east, north = extent.xMaximum(), extent.yMaximum()
        map_settings = options.overview_map_settings
        return {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": json.loads(
                        options.geographic_polygon.forcePolygonCounterClockwise().asJson()
                    )
                    if options.geographic_polygon is not None
                    else {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [west, south],
                                [east, south],
                                [east, north],
                                [west, north],
                                [west, south],
                            ]
                        ],
                    },
                    "properties": {
                        "name": options.root_dir,
                        "bounds": [west, south, east, north],
                        "output_format": options.writer_mode.value,
                        "image_format": options.image_format.lower(),
                        "tile_size": map_settings.outputSize().width(),
                        "metatile_size": options.metatile_size,
                        "renderer": "processing"
                        if options.used_processing
                        else "qtiles",
                        "min_zoom": options.min_zoom,
                        "max_zoom": options.max_zoom,
                        "tile_count": options.tile_count,
                        "dpi": map_settings.outputDpi(),
                        "jpeg_quality": options.quality
                        if options.image_format.lower() == "jpg"
                        else None,
                        "antialiasing": map_settings.testFlag(
                            Qgis.MapSettingsFlag.Antialiasing
                        ),
                        "transparent_background": map_settings.backgroundColor().alpha()
                        == 0,
                        "render_outside_tiles": options.render_outside_tiles,
                        "clip_to_extent": options.clip_to_extent,
                        "tile_numbering": "TMS"
                        if options.tms_convention
                        else "XYZ",
                        "mbtiles_compression": options.compression,
                        "write_json_metadata": options.write_json_metadata,
                        "write_overview": options.write_overview,
                        "write_mapurl": options.write_mapurl,
                        "viewer": options.viewer_mode.value,
                        "viewer_controls": vars(options.viewer_controls)
                        if options.viewer_mode is not ViewerMode.NONE
                        else None,
                    },
                }
            ],
        }

    def __write_export_extent(self, export_extent: Dict[str, Any]) -> None:
        if self.__options.writer_mode.is_directory:
            file_path = self.__output_path / self.__root_dir / "extent.geojson"
        else:
            file_path = self.__output_path.with_name(
                f"{self.__output_path.name}.extent.geojson"
            )
        try:
            file_path.write_text(
                json.dumps(
                    export_extent,
                    allow_nan=False,
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        except (OSError, ValueError) as error:
            raise TileGenerationWarning(
                log_message=f"Failed to write export extent to {file_path}: {error}",
                user_message=QgsApplication.translate(
                    "QTiles", "The export extent GeoJSON was not saved."
                ),
            ) from error

    def __write_viewer(self, export_extent: Dict[str, Any]) -> None:
        """
        Generate the selected HTML viewer in the tile directory.

        :returns: None
        """
        mode = self.__options.viewer_mode
        template_name = (
            "viewer.html" if mode is ViewerMode.LEAFLET else "openlayers.html"
        )
        template_file = QFile(f":/plugins/qtiles/resources/{template_name}")
        # fmt: off
        utils.ensure_operation_succeeded(
            template_file.open(QIODevice.OpenModeFlag.ReadOnly),
            log_message="Failed to open viewer template resource",
            user_message=QgsApplication.translate(
                "QTiles", "Viewer files were not fully generated."
            ),
            detail=QgsApplication.translate(
                "QTiles",
                "Could not read the embedded HTML template for the viewer."
            ),
            warning=True,
        )
        # fmt: on

        html = template_file.readAll().data().decode()
        template_file.close()
        viewer_template = utils.ViewerTemplate(html)

        viewer_dir = self.__output_path / self.__root_dir
        utils.copy_viewer_assets(viewer_dir, mode)

        row = (
            "{-y}"
            if mode is ViewerMode.OPENLAYERS and self.__options.tms_convention
            else "{y}"
        )
        extension = self.__options.image_format.lower()

        def translate(text: str) -> str:
            return QgsApplication.translate("TilesetViewer", text)

        extent = self.__options.extent
        config = {
            "name": self.__root_dir,
            "tileUrl": f"./{TILES_SUBDIRECTORY}/{{z}}/{{x}}/{row}.{extension}",
            "tms": self.__options.tms_convention,
            "minZoom": self.__options.min_zoom,
            "maxZoom": self.__options.max_zoom,
            "controls": vars(self.__options.viewer_controls),
            "includesOpenStreetMap": self.__options.includes_openstreetmap,
            "bounds": [
                extent.xMinimum(),
                extent.yMinimum(),
                extent.xMaximum(),
                extent.yMaximum(),
            ],
            "labels": {
                "boundary": translate("Tileset boundary"),
                "zoomIn": translate("Zoom in"),
                "zoomOut": translate("Zoom out"),
                "location": translate("My location"),
                "locationError": translate("Could not find your location."),
                "levels": translate("Tile levels"),
                "fit": translate("Full extent"),
                "opacity": translate("Tile opacity"),
                "layers": translate("Layers"),
            },
            # Embed the same geometry so the viewer also works from file://.
            "exportExtent": export_extent["features"][0]["geometry"],
            "tilePixelRatio": self.__options.overview_map_settings.outputSize().width()
            / 256,
        }

        output_html = viewer_template.substitute(
            title=escape(self.__root_dir),
            language=escape(interface_language()),
            # A script element can end at a literal </script> even inside JSON.
            config=json.dumps(config, allow_nan=False).replace("<", "\\u003c"),
        )
        index_path = viewer_dir / "index.html"
        try:
            index_path.write_text(output_html, encoding="utf-8")
        except OSError as error:
            # fmt: off
            raise TileGenerationWarning(
                log_message=f"Failed to write viewer HTML file: {index_path}",
                user_message=QgsApplication.translate(
                    "QTiles", "Viewer files were not fully generated."
                ),
                detail=QgsApplication.translate(
                    "QTiles",
                    "Could not write the viewer HTML file to '{path}'."
                ).format(path=index_path, error=str(error)),
            ) from error
            # fmt: on

    def __write_json_metadata(self) -> None:
        """
        Writes a JSON metadata file describing the tile set.

        :returns: None
        """
        if self.__output_path.is_dir():
            file_path = self.__output_path / f"{self.__root_dir}.json"
        else:
            base_name = self.__output_path.stem
            file_path = self.__output_path.parent / f"{base_name}.json"

        extent = self.__options.extent
        info = {
            "name": self.__root_dir,
            "format": self.__options.image_format.lower(),
            "minZoom": self.__options.min_zoom,
            "maxZoom": self.__options.max_zoom,
            "bounds": [
                extent.xMinimum(),
                extent.yMinimum(),
                extent.xMaximum(),
                extent.yMaximum(),
            ],
        }
        try:
            with open(str(file_path), "w", encoding="utf-8") as json_file:
                json.dump(info, json_file)
        except IOError as error:
            # fmt: off
            raise TileGenerationError(
                log_message=f"Failed to write JSON metadata file: {file_path}",
                user_message=QgsApplication.translate(
                    "QTiles", "JSON metadata file was not generated."
                ),
                detail=QgsApplication.translate(
                    "QTiles",
                    "Could not write the JSON metadata file to '{path}'."
                ).format(path=file_path, error=str(error)),
            ) from error
            # fmt: on
