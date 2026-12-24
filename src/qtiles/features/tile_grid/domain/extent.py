import math
from typing import Tuple

from .inventory import WORLD_WIDTH, Bounds


def latitude_from_mercator_y(mercator_y: float) -> float:
    """Convert a Web Mercator ordinate in meters to latitude in degrees."""
    return math.degrees(
        math.atan(math.sinh(2 * math.pi * mercator_y / WORLD_WIDTH))
    )


def mercator_y_from_latitude(latitude: float) -> float:
    """Convert a latitude within the XYZ world to a Mercator ordinate."""
    radius = WORLD_WIDTH / (2 * math.pi)
    return radius * math.asinh(math.tan(math.radians(latitude)))


def translate_extent(
    bounds: Bounds,
    anchor: Tuple[float, float],
    point: Tuple[float, float],
    domain: Bounds,
    *,
    preserve_tile_height: bool,
) -> Bounds:
    """Move the selection within the world while retaining its geographic or XYZ height."""
    west, south, east, north = bounds
    dx = max(
        domain[0] - west,
        min(domain[2] - east, point[0] - anchor[0]),
    )
    if preserve_tile_height:
        # XYZ rows are evenly spaced in Mercator, not in latitude.
        # Translate by the pointer's Mercator displacement and preserve
        # the entire span when stopping against the edge of the world.
        south_y = mercator_y_from_latitude(south)
        north_y = mercator_y_from_latitude(north)
        dy = max(
            mercator_y_from_latitude(domain[1]) - south_y,
            min(
                mercator_y_from_latitude(domain[3]) - north_y,
                mercator_y_from_latitude(point[1])
                - mercator_y_from_latitude(anchor[1]),
            ),
        )
        if dy:
            south = max(domain[1], latitude_from_mercator_y(south_y + dy))
            north = min(domain[3], latitude_from_mercator_y(north_y + dy))
    else:
        dy = max(
            domain[1] - south,
            min(domain[3] - north, point[1] - anchor[1]),
        )
        south += dy
        north += dy
    return (west + dx, south, east + dx, north)
