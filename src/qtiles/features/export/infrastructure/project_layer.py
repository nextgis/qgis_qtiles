from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from osgeo import gdal
from qgis.core import Qgis, QgsProviderRegistry, QgsRasterLayer
from qgis.PyQt.QtCore import QUrl

from qtiles.features.export.domain.constants import TILES_SUBDIRECTORY
from qtiles.features.export.domain.formats import TilesWriterMode
from qtiles.platform.qgis.layers.wms import encode_tile_uri


def _has_raster_driver(name: str) -> bool:
    driver = gdal.GetDriverByName(name)
    return (
        driver is not None
        and driver.GetMetadataItem("DCAP_RASTER") == "YES"
        and driver.GetMetadataItem("DCAP_OPEN") == "YES"
    )


def project_tileset_provider(mode: TilesWriterMode) -> Optional[str]:
    """Find a provider that can open this writer's raster tile output."""
    registry = QgsProviderRegistry.instance()
    providers = registry.providerList()
    if mode is TilesWriterMode.DIR:
        return "wms" if "wms" in providers else None
    if mode is TilesWriterMode.WEB:
        return None
    if mode is TilesWriterMode.ZIP:
        # GDAL can read archive members via /vsizip/, but the native XYZ
        # provider cannot use that GDAL path as a tile URL template.
        return None

    driver_name = {
        TilesWriterMode.MBTILES: "MBTiles",
        TilesWriterMode.PMTILES: "PMTiles",
    }.get(mode)
    if "gdal" in providers and driver_name and _has_raster_driver(driver_name):
        return "gdal"
    if mode is TilesWriterMode.MBTILES and "wms" in providers:
        return "wms"

    for candidate in registry.preferredProvidersForUri(
        f"tiles{mode.file_extension}"
    ):
        key = candidate.metadata().key()
        if key != "gdal" and Qgis.LayerType.Raster in candidate.layerTypes():
            return key
    return None


@dataclass(frozen=True)
class ProjectTilesetSource:
    """Keep the layer source corresponding to an export in progress."""

    name: str
    uri: str
    provider: str

    def create_layer(self) -> QgsRasterLayer:
        """Open the exported raster on the GUI thread."""
        return QgsRasterLayer(self.uri, self.name, self.provider)


def project_tileset_source(
    mode: TilesWriterMode,
    path: Path,
    name: str,
    *,
    image_format: str,
    tile_size: int,
    min_zoom: int,
    max_zoom: int,
    tms: bool,
) -> Optional[ProjectTilesetSource]:
    """Build the layer source before starting a supported export."""
    provider = project_tileset_provider(mode)
    if provider is None:
        return None
    path = path.absolute()
    uri = str(path)
    if provider == "wms" and mode in (
        TilesWriterMode.DIR,
        TilesWriterMode.MBTILES,
    ):
        url = QUrl.fromLocalFile(
            str(path / TILES_SUBDIRECTORY) if mode.is_directory else uri
        )
        if mode is TilesWriterMode.MBTILES:
            url.setScheme("mbtiles")
            source_type = "mbtiles"
        else:
            source_type = "xyz"
        tile_url = url.toString(QUrl.ComponentFormattingOption.FullyEncoded)
        if source_type == "xyz":
            row = "{-y}" if tms else "{y}"
            tile_url += f"/{{z}}/{{x}}/{row}.{image_format.lower()}"
        uri = encode_tile_uri(
            {
                "type": source_type,
                "url": tile_url,
                "zmin": min_zoom,
                "zmax": max_zoom,
                "tilePixelRatio": tile_size / 256,
            },
        )
        if not uri:
            return None
    return ProjectTilesetSource(name, uri, provider)
