from typing import Optional, Tuple

from qgis.core import (
    QgsDataSourceUri,
    QgsMapLayer,
    QgsMapLayerUtils,
    QgsRasterLayer,
)
from qgis.PyQt.QtCore import QUrl


def xyz_layer_uri(layer: QgsMapLayer) -> Optional[QgsDataSourceUri]:
    if not isinstance(layer, QgsRasterLayer) or layer.providerType() != "wms":
        return None
    # Keep provider-specific and repeated parameters when editing zoom limits.
    uri = QgsDataSourceUri()
    uri.setEncodedUri(layer.source())
    return uri if uri.param("type") == "xyz" else None


def xyz_zoom_limits(uri: QgsDataSourceUri) -> Tuple[int, int]:
    """Use the XYZ provider defaults for omitted zoom bounds."""
    return int(uri.param("zmin") or 0), int(uri.param("zmax") or 18)


def fixed_zoom_uri(uri: QgsDataSourceUri, zoom: int) -> str:
    locked = QgsDataSourceUri(uri)
    for parameter in ("zmin", "zmax"):
        locked.removeParam(parameter)
        locked.setParam(parameter, str(zoom))
    return bytes(locked.encodedUri()).decode()


def xyz_has_osm_pixel_ratio(layer: QgsMapLayer, url: str) -> bool:
    """Match the OSM DPI default, including QGIS versions before its public API."""
    if hasattr(QgsMapLayerUtils, "isOpenStreetMapLayer"):
        return QgsMapLayerUtils.isOpenStreetMapLayer(layer)
    host = QUrl(url).host().lower()
    return host == "tile.openstreetmap.org" or host.endswith(
        ".tile.openstreetmap.org"
    )
