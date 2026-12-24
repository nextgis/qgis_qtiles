import math
from dataclasses import dataclass
from typing import List, Optional

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsMapLayer,
    QgsMapSettings,
    QgsProject,
    QgsRasterBlock,
    QgsRasterBlockFeedback,
    QgsRasterDataProvider,
    QgsRasterProjector,
    QgsRectangle,
)

from qtiles.features.tile_grid.domain.inventory import (
    MAX_LATITUDE,
    WORLD_WIDTH,
)
from qtiles.platform.qgis.layers.xyz import (
    xyz_has_osm_pixel_ratio,
    xyz_layer_uri,
)


class _ResolutionProbe(QgsRasterDataProvider):
    def __init__(self) -> None:
        super().__init__()
        self.resolution: Optional[float] = None

    def clone(self) -> "_ResolutionProbe":
        return _ResolutionProbe()

    def bandCount(self) -> int:
        return 1

    def dataType(self, bandNo: int) -> Qgis.DataType:
        return Qgis.DataType.ARGB32_Premultiplied

    def extent(self) -> QgsRectangle:
        half = WORLD_WIDTH / 2
        return QgsRectangle(-half, -half, half, half)

    def block(
        self,
        bandNo: int,
        boundingBox: QgsRectangle,
        width: int,
        height: int,
        feedback: Optional[QgsRasterBlockFeedback] = None,
    ) -> Optional[QgsRasterBlock]:
        self.resolution = boundingBox.width() / width if width else None
        return None


def source_resolution(settings: QgsMapSettings) -> float:
    """Estimate source pixel width using QGIS reprojection without imagery."""
    ratio = settings.devicePixelRatio()
    mercator = QgsCoordinateReferenceSystem.fromEpsgId(3857)
    if settings.destinationCrs() == mercator:
        return settings.mapUnitsPerPixel() / ratio
    probe = _ResolutionProbe()
    projector = QgsRasterProjector()
    projector.setInput(probe)
    projector.setCrs(
        mercator,
        settings.destinationCrs(),
        QgsProject.instance().transformContext(),
    )
    width = max(1, round(settings.outputSize().width() * ratio))
    height = max(1, round(settings.outputSize().height() * ratio))
    extent = settings.visibleExtent()
    # Preserve the projector's viewport-dependent resolution choice, including
    # its handling of world-edge discontinuities. Bound only pathological
    # geographic probes: refining invalid/wrapped control points at full canvas
    # size can take seconds even though no raster pixels are requested.
    geographic = (
        settings.destinationCrs()
        == QgsCoordinateReferenceSystem.fromEpsgId(4326)
    )
    bounded = geographic and (
        extent.xMinimum() < -180
        or extent.xMaximum() > 180
        or extent.yMinimum() < -MAX_LATITUDE
        or extent.yMaximum() > MAX_LATITUDE
        or extent.width() >= 180
    )
    reduction = max(1.0, max(width, height) / 256) if bounded else 1.0
    probe_width = max(1, round(width / reduction))
    probe_height = max(1, round(height / reduction))
    projector.block(
        1,
        extent,
        probe_width,
        probe_height,
    )
    if probe.resolution is None or probe.resolution <= 0:
        raise ValueError("Cannot determine XYZ source resolution")
    return probe.resolution * probe_width / width


def nearest_zoom(
    resolution: float,
    minimum: int = 0,
    maximum: int = 30,
    tile_ratio: float = 1,
) -> int:
    """Match QGIS absolute-resolution comparison, with coarser-level ties."""
    if not math.isfinite(resolution) or resolution <= 0:
        raise ValueError("Invalid XYZ resolution")
    return min(
        range(minimum, maximum + 1),
        key=lambda z: (
            abs(WORLD_WIDTH / (256 * tile_ratio * (1 << z)) - resolution),
            z,
        ),
    )


@dataclass(frozen=True)
class ReferenceZoom:
    current: int
    labels: int
    source_name: str
    # Native provider request zoom is not exposed by the public PyQGIS API.
    # Never call a formula-derived result "confirmed".
    confirmed: bool = False


def xyz_resolution_at_96_dpi(
    settings: QgsMapSettings, resolution: float
) -> float:
    """Normalize the source pixel width using the XYZ provider DPI rule."""
    return (
        resolution
        * math.floor(settings.outputDpi() * settings.devicePixelRatio())
        / 96
    )


def reference_zoom(
    settings: QgsMapSettings,
    layers: List[QgsMapLayer],
    resolution: Optional[float] = None,
) -> ReferenceZoom:
    """Choose the first eligible visible XYZ raster in canvas stacking order.

    Read known tile ratio, native resolutions and source limits, including OSM
    DPI handling. All results are explicitly estimates: native requests/cached
    fallback imagery cannot be observed reliably through the public API.
    """
    if resolution is None:
        resolution = source_resolution(settings)
    normalized_resolution = xyz_resolution_at_96_dpi(settings, resolution)
    current = nearest_zoom(normalized_resolution)
    for layer in layers:
        uri = xyz_layer_uri(layer)
        if uri is None:
            continue
        if layer.opacity() <= 0 or (
            layer.hasScaleBasedVisibility()
            and not layer.isInScaleRange(settings.scale())
        ):
            continue
        if layer.crs() != QgsCoordinateReferenceSystem.fromEpsgId(3857):
            continue
        try:
            ratio = max(0.0, float(uri.param("tilePixelRatio") or 0))
        except ValueError:
            continue
        if ratio == 0 and xyz_has_osm_pixel_ratio(layer, uri.param("url")):
            ratio = 1
        provider = layer.dataProvider()
        resolutions = provider.nativeResolutions()
        if not resolutions:
            continue
        source_res = normalized_resolution / ratio if ratio else resolution
        actual_ratio = ratio or 1
        chosen = min(
            resolutions, key=lambda value: (abs(value - source_res), -value)
        )
        labels = nearest_zoom(chosen, tile_ratio=actual_ratio)
        return ReferenceZoom(labels, labels, layer.name())
    return ReferenceZoom(current, current, "")
