from qgis.core import QgsRectangle

from qtiles.features.tile_grid.domain.inventory import MAX_LATITUDE


def compute_target_extent(extent: QgsRectangle) -> QgsRectangle:
    """Clamp a WGS84 extent to Web Mercator bounds."""
    return extent.intersect(
        QgsRectangle(-180, -MAX_LATITUDE, 180, MAX_LATITUDE)
    )
