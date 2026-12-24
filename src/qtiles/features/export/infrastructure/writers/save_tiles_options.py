from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from qgis.core import QgsGeometry, QgsMapSettings, QgsRectangle

from qtiles.features.export.domain.formats import (
    TilesWriterMode,
    ViewerControls,
    ViewerMode,
)


@dataclass
class SaveTilesOptions:
    """
    Container for configuration options related to saving auxiliary
    artifacts such as metadata, overview images, and viewers.

    :param output_path: Destination path or file for the writer.
    :type output_path: Path
    :param root_dir: Tile set name.
    :type root_dir: str
    :param image_format: Image format string.
    :type image_format: str
    :param quality: JPEG quality (0–100), or -1 for default PNG encoding.
    :type quality: int
    :param min_zoom: Minimum zoom level.
    :type min_zoom: int
    :param max_zoom: Maximum zoom level.
    :type max_zoom: int
    :param extent: Geographic extent.
    :type extent: QgsRectangle
    :param overview_map_settings: Map settings to use for overview rendering.
    :type overview_map_settings: QgsMapSettings
    :param writer_mode: Output format for the tileset.
    :param tile_count: Number of generated tiles.
    :param metatile_size: Effective maximum number of tiles per render block side.
    :param used_processing: Whether native QGIS Processing rendered the tiles.
    :param geographic_polygon: Optional exact WGS 84 selection geometry.
    :param clip_to_extent: Whether to mask pixels outside the export extent.
    :param render_outside_tiles: Whether to include tiles outside layer extents.
    :param compression: Enable compression.
    :type compression: bool
    :param tms_convention: Whether tile indexing uses TMS (DIR writer only).
    :type tms_convention: bool
    :param write_mapurl: Whether to generate .mapurl file (DIR only).
    :type write_mapurl: bool
    :param write_overview: Whether to generate overview image.
    :type write_overview: bool
    :param viewer_mode: HTML viewer to generate for a tile directory.
    :param viewer_controls: Controls to include in the HTML map.
    :param includes_openstreetmap: Whether the rendered tiles need OSM credit.
    :param write_json_metadata: Whether to write JSON metadata file.
    :type write_json_metadata: bool
    """

    output_path: Path
    root_dir: str
    image_format: str
    quality: int
    min_zoom: int
    max_zoom: int
    extent: QgsRectangle
    overview_map_settings: QgsMapSettings
    writer_mode: TilesWriterMode
    tile_count: int
    metatile_size: int

    used_processing: bool = False
    geographic_polygon: Optional[QgsGeometry] = None
    clip_to_extent: bool = False
    render_outside_tiles: bool = False
    compression: bool = False
    tms_convention: bool = False
    write_mapurl: bool = False
    write_overview: bool = False
    viewer_mode: ViewerMode = ViewerMode.NONE
    write_json_metadata: bool = False
    viewer_controls: ViewerControls = ViewerControls()
    includes_openstreetmap: bool = False
