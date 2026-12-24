from dataclasses import dataclass
from enum import Enum
from typing import Tuple

TILE_IMAGE_FORMATS = ("png", "jpg")


@dataclass(frozen=True)
class TileOutputProfile:
    sizes: Tuple[int, ...]
    default_size: int = 256
    # The first image format is the recommended default.
    image_formats: Tuple[str, ...] = TILE_IMAGE_FORMATS


class ViewerMode(Enum):
    """Select an optional publication result for a tileset."""

    NONE = "none"
    LEAFLET = "leaflet"
    OPENLAYERS = "openlayers"
    WEBMAP = "webmap"
    TMS = "tms"
    WMS = "wms"

    @property
    def is_web_publication(self) -> bool:
        return self in (ViewerMode.WEBMAP, ViewerMode.TMS, ViewerMode.WMS)


@dataclass(frozen=True)
class ViewerControls:
    zoom: bool = True
    location: bool = False
    levels: bool = False
    scale: bool = True
    fit: bool = True
    opacity: bool = True


class TilesWriterMode(Enum):
    """
    Enumeration of supported tile writer modes.
    """

    DIR = "DIR"
    ZIP = "ZIP"
    NGM = "NGM"
    MBTILES = "MBTILES"
    PMTILES = "PMTILES"
    WEB = "WEB"

    @property
    def tile_profile(self) -> TileOutputProfile:
        """Return the tile options offered for this output's target readers."""
        return _TILE_PROFILES[self]

    @property
    def file_extension(self) -> str:
        """
        Return the file extension associated with the writer mode.

        :returns: File extension including the leading dot
        """
        file_extension_mapping = {
            TilesWriterMode.DIR: "",
            TilesWriterMode.ZIP: ".zip",
            TilesWriterMode.MBTILES: ".mbtiles",
            TilesWriterMode.PMTILES: ".pmtiles",
            TilesWriterMode.NGM: ".ngrc",
            TilesWriterMode.WEB: "",
        }

        return file_extension_mapping[self]

    @property
    def is_directory(self) -> bool:
        """
        Return whether the writer mode outputs to a directory.

        :returns: ``True`` if the output target is a directory.
        """
        return self is TilesWriterMode.DIR


_LOOSE_TILE_PROFILE = TileOutputProfile((128, 256, 512, 1024, 2048))
_TILE_PROFILES = {
    TilesWriterMode.DIR: _LOOSE_TILE_PROFILE,
    TilesWriterMode.ZIP: _LOOSE_TILE_PROFILE,
    # Limit the packaged formats to common raster tile sizes for interoperability.
    TilesWriterMode.MBTILES: TileOutputProfile((256, 512)),
    TilesWriterMode.PMTILES: TileOutputProfile((256, 512), default_size=512),
    # Keep the established QTiles profile for compatibility with mobile importers.
    TilesWriterMode.NGM: TileOutputProfile((256,), image_formats=("png",)),
    TilesWriterMode.WEB: TileOutputProfile((256,)),
}
