from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from qgis.core import (
    QgsGeometry,
    QgsRectangle,
)

from qtiles.features.export.domain.constants import (
    DEFAULT_METATILE_SIZE,
)
from qtiles.features.export.domain.formats import (
    TilesWriterMode,
    ViewerControls,
    ViewerMode,
)


@dataclass(frozen=True)
class ExportOptions:
    """Export settings captured before rendering starts."""

    writer_mode: TilesWriterMode
    extent: QgsRectangle
    min_zoom: int
    max_zoom: int
    tile_size: int
    quality: int
    dpi: int
    image_format: str
    output_path: Path
    root_dir: str
    antialiasing: bool
    is_background_transparent: bool
    tms_convention: bool
    mbtiles_compression: bool
    json_file: bool
    overview: bool
    map_url: bool
    viewer_mode: ViewerMode
    clip_to_extent: bool = False
    render_outside_tiles: bool = False
    metatile_size: int = DEFAULT_METATILE_SIZE
    prefer_processing: bool = False
    polygon: Optional[QgsGeometry] = None
    geographic_polygon: Optional[QgsGeometry] = None
    viewer_controls: ViewerControls = ViewerControls()

    @property
    def target(self) -> Path:
        if self.writer_mode.is_directory:
            return self.output_path / self.root_dir
        return self.output_path
