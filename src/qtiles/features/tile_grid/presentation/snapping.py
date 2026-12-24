import math
from dataclasses import dataclass
from typing import Callable, Optional, Sequence, Tuple

from qgis.core import QgsCsException, QgsPointXY, QgsRectangle
from qgis.PyQt.QtCore import QRectF

from qtiles.features.tile_grid.domain.extent import latitude_from_mercator_y
from qtiles.features.tile_grid.domain.inventory import (
    MAX_LATITUDE,
    WORLD_WIDTH,
    Bounds,
    TileBlock,
    index_range,
    tile_bounds,
)

SNAP_TOLERANCE_PX = 8


def rectangle_bounds(rectangle: QgsRectangle) -> Bounds:
    """Return exact rectangle coordinates in west, south, east, north order."""
    return (
        rectangle.xMinimum(),
        rectangle.yMinimum(),
        rectangle.xMaximum(),
        rectangle.yMaximum(),
    )


def _longitude(mercator_x: float) -> float:
    return mercator_x / WORLD_WIDTH * 360


@dataclass(frozen=True)
class SnapMatch:
    side: int
    coordinate: float
    distance: float


class ExtentSnapTargets:
    """Find nearby tile boundaries at the finest grid level for the view.

    Coarser grid lines are also boundaries at this level. Targets are limited
    to the viewport, not to the starting extent or its clipped drawing.
    """

    def __init__(self, zoom: int, view: QgsRectangle) -> None:
        self._zoom = zoom
        self._view = (
            _longitude(view.xMinimum()),
            latitude_from_mercator_y(view.yMinimum()),
            _longitude(view.xMaximum()),
            latitude_from_mercator_y(view.yMaximum()),
        )

    def _side_boundaries(
        self, cells: TileBlock, side: int
    ) -> Tuple[float, float]:
        index = (cells.left, cells.bottom, cells.right, cells.top)[side]
        if side % 2 == 0:
            west, _, east, _ = tile_bounds(self._zoom, index, 0)
            return west, east
        _, south, _, north = tile_bounds(self._zoom, 0, index)
        return south, north

    def aligned_coordinate(
        self, side: int, coordinate: float
    ) -> Optional[float]:
        """Recognize a derived grid edge without applying another pixel snap."""
        # Only the coordinate on the side's axis matters. Use the same XYZ
        # range search as the inventory to locate its neighboring boundaries.
        if side % 2 == 0:
            search_coordinate = max(-180, min(180, coordinate))
            bounds = (search_coordinate, 0, search_coordinate, 0)
        else:
            search_coordinate = max(
                -MAX_LATITUDE, min(MAX_LATITUDE, coordinate)
            )
            bounds = (0, search_coordinate, 0, search_coordinate)
        cells = index_range(bounds, self._zoom)
        if cells is not None:
            for boundary in self._side_boundaries(cells, side):
                # Translation and mirroring can move a coincident edge just
                # outside the tile. Allow arithmetic roundoff, not a visible gap.
                if math.isclose(
                    coordinate, boundary, rel_tol=0, abs_tol=1e-12
                ):
                    return boundary
        return None

    def matches(
        self,
        extent: QgsRectangle,
        sides: Sequence[int],
        project: Callable[[QgsPointXY], QgsPointXY],
        viewport: QRectF,
    ) -> Tuple[SnapMatch, ...]:
        """Find the closest visible match on each selected axis in logical pixels."""
        bounds = rectangle_bounds(extent)
        cells = index_range(bounds, self._zoom)
        if cells is None:
            return ()
        # Probe only the two exact XYZ boundaries around each moving side.
        # This avoids building the grid for all tiles in the viewport.
        matches = []
        for axis, vertical in enumerate((True, False)):
            along_axis = 1 - axis
            low = max(bounds[along_axis], self._view[along_axis])
            high = min(bounds[along_axis + 2], self._view[along_axis + 2])
            if low > high:
                continue
            best: Optional[SnapMatch] = None
            for side in sides:
                if side % 2 != axis:
                    continue
                for coordinate in self._side_boundaries(cells, side):
                    for along in (low, (low + high) / 2, high):
                        original = (
                            QgsPointXY(bounds[side], along)
                            if vertical
                            else QgsPointXY(along, bounds[side])
                        )
                        snapped = (
                            QgsPointXY(coordinate, along)
                            if vertical
                            else QgsPointXY(along, coordinate)
                        )
                        try:
                            target = project(snapped)
                            if not viewport.contains(target.x(), target.y()):
                                continue
                            source = project(original)
                        except QgsCsException:
                            continue
                        distance = math.hypot(
                            source.x() - target.x(), source.y() - target.y()
                        )
                        if distance <= SNAP_TOLERANCE_PX and (
                            best is None or distance < best.distance
                        ):
                            best = SnapMatch(side, coordinate, distance)
            if best is not None:
                matches.append(best)
        return tuple(matches)
