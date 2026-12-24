from typing import Dict, List, Optional, Tuple

from qgis.core import (
    QgsMapLayer,
    QgsMapLayerStyle,
)
from qgis.PyQt.QtCore import QCoreApplication

from qtiles.platform.qgis.layers.xyz import (
    fixed_zoom_uri,
    xyz_layer_uri,
    xyz_zoom_limits,
)
from qtiles.shared.exceptions import TileGenerationError


def xyz_layers_already_locked(
    layers: List[QgsMapLayer], min_zoom: int, max_zoom: int
) -> bool:
    """Check whether Processing can preserve the export's native XYZ levels."""
    return all(
        xyz_zoom_limits(uri) == (min_zoom, max_zoom) and min_zoom == max_zoom
        for uri in (xyz_layer_uri(layer) for layer in layers)
        if uri is not None
    )


def shared_xyz_zoom_limits(
    layers: List[QgsMapLayer],
) -> Optional[Tuple[int, int]]:
    """Intersect configured XYZ zoom ranges, or return None for no limits.

    A minimum greater than the maximum means the sources have no common zoom.
    """
    limits = []
    for layer in layers:
        uri = xyz_layer_uri(layer)
        if uri is not None:
            try:
                limits.append(xyz_zoom_limits(uri))
            except ValueError:
                # An invalid limit is not reliable enough to shade the scale.
                continue
    if not limits:
        return None
    return max(minimum for minimum, _ in limits), min(
        maximum for _, maximum in limits
    )


def validate_xyz_levels(
    layers: List[QgsMapLayer], min_zoom: int, max_zoom: int
) -> None:
    """Reject unavailable native zooms before overwriting export destinations."""
    for layer in layers:
        uri = xyz_layer_uri(layer)
        if uri is None:
            continue
        minimum, maximum = xyz_zoom_limits(uri)
        if min_zoom < minimum or max_zoom > maximum:
            raise TileGenerationError(
                log_message="XYZ source zoom limits do not cover the requested export levels.",
                user_message=QCoreApplication.translate(
                    "QTiles",
                    'XYZ source "{source}" supports Z{minimum}–Z{maximum}, but export requests Z{first}–Z{last}. Adjust the export range or the source zoom limits.',
                ).format(
                    source=layer.name(),
                    minimum=minimum,
                    maximum=maximum,
                    first=min_zoom,
                    last=max_zoom,
                ),
            )


def fixed_xyz_layers(
    layers: List[QgsMapLayer], min_zoom: int, max_zoom: int
) -> Dict[int, List[QgsMapLayer]]:
    """Snapshot XYZ providers in the GUI thread without changing project layers."""
    validate_xyz_levels(layers, min_zoom, max_zoom)
    result = {zoom: list(layers) for zoom in range(min_zoom, max_zoom + 1)}
    for index, layer in enumerate(layers):
        uri = xyz_layer_uri(layer)
        if uri is None:
            continue
        style = QgsMapLayerStyle()
        style.readFromLayer(layer)
        for zoom in result:
            snapshot = layer.clone()
            if snapshot is None:
                raise RuntimeError("Failed to snapshot XYZ layer")
            snapshot.setDataSource(
                fixed_zoom_uri(uri, zoom), layer.name(), "wms", False
            )
            if not snapshot.isValid():
                raise RuntimeError("Failed to lock XYZ source zoom")
            style.writeToLayer(snapshot)
            result[zoom][index] = snapshot
    return result
