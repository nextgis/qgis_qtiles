import math
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

from qgis.core import (
    QgsGeometry,
    QgsPointXY,
    QgsRectangle,
)

from qtiles.features.tile_grid.domain.inventory import (
    WORLD_WIDTH,
    TileInventory,
    merge_intervals,
)


@dataclass(frozen=True)
class GridLine:
    z: int
    vertical: bool
    coordinate: float
    start: float
    end: float
    dimmed: bool = False


def visible_lines(
    inventory: TileInventory,
    levels: Tuple[int, ...],
    view: QgsRectangle,
    current: Optional[int] = None,
) -> Tuple[GridLine, ...]:
    """Create unique visible boundary intervals, never per-cell outlines.

    Even child boundary indices belong to an ancestor and are omitted. At the
    minimum allowed level every boundary, including both world edges, is kept.
    Union intervals also prevent duplicates between filtered source ranges.
    With a current level, dim ancestor portions outside its inventory coverage
    without drawing overlapping edges or enumerating individual tiles.
    """
    if not levels:
        return ()
    half = WORLD_WIDTH / 2
    segments: Dict[Tuple[int, bool, int], List[Tuple[float, float]]] = {}
    for block in inventory.blocks:
        z = block.z
        if z not in levels:
            continue
        step = WORLD_WIDTH / (1 << z)
        x0, x1 = -half + block.left * step, -half + (block.right + 1) * step
        y0, y1 = half - (block.bottom + 1) * step, half - block.top * step
        if (
            x1 < view.xMinimum()
            or x0 > view.xMaximum()
            or y1 < view.yMinimum()
            or y0 > view.yMaximum()
        ):
            continue
        left = max(block.left, math.ceil((view.xMinimum() + half) / step))
        right = min(
            block.right + 1, math.floor((view.xMaximum() + half) / step)
        )
        top = max(block.top, math.ceil((half - view.yMaximum()) / step))
        bottom = min(
            block.bottom + 1, math.floor((half - view.yMinimum()) / step)
        )
        for vertical, first, last, start, end in (
            (
                True,
                left,
                right,
                max(y0, view.yMinimum()),
                min(y1, view.yMaximum()),
            ),
            (
                False,
                top,
                bottom,
                max(x0, view.xMinimum()),
                min(x1, view.xMaximum()),
            ),
        ):
            if end <= start:
                continue
            for index in range(first, last + 1):
                if z != levels[0] and index % 2 == 0:
                    continue
                segments.setdefault((z, vertical, index), []).append(
                    (start, end)
                )
    lines = []
    for (z, vertical, index), intervals in segments.items():
        step = WORLD_WIDTH / (1 << z)
        coordinate = -half + index * step if vertical else half - index * step
        for start, end in merge_intervals(intervals):
            lines.append(GridLine(z, vertical, coordinate, start, end))
    if current is None or current not in levels:
        return tuple(lines)
    current_blocks = [
        block for block in inventory.blocks if block.z == current
    ]
    result = []
    step = WORLD_WIDTH / (1 << current)
    for line in lines:
        if line.z >= current:
            result.append(line)
            continue
        coverage = []
        for block in current_blocks:
            west, east = (
                -half + block.left * step,
                -half + (block.right + 1) * step,
            )
            south, north = (
                half - (block.bottom + 1) * step,
                half - block.top * step,
            )
            minimum, maximum = (
                (west, east) if line.vertical else (south, north)
            )
            if (
                minimum - step * 1e-9
                <= line.coordinate
                <= maximum + step * 1e-9
            ):
                start = max(line.start, south if line.vertical else west)
                end = min(line.end, north if line.vertical else east)
                if start < end:
                    coverage.append((start, end))
        position = line.start
        for start, end in merge_intervals(coverage):
            if position < start:
                result.append(
                    replace(line, start=position, end=start, dimmed=True)
                )
            result.append(replace(line, start=start, end=end))
            position = end
        if position < line.end:
            result.append(replace(line, start=position, dimmed=True))
    return tuple(result)


def clip_lines(
    lines: Tuple[GridLine, ...], clip: QgsRectangle
) -> Tuple[GridLine, ...]:
    """Clip existing grid boundaries without inventing selection-border lines."""
    result = []
    for line in lines:
        minimum, maximum = (
            (clip.xMinimum(), clip.xMaximum())
            if line.vertical
            else (clip.yMinimum(), clip.yMaximum())
        )
        if not minimum <= line.coordinate <= maximum:
            continue
        start = max(
            line.start, clip.yMinimum() if line.vertical else clip.xMinimum()
        )
        end = min(
            line.end, clip.yMaximum() if line.vertical else clip.xMaximum()
        )
        if start < end:
            result.append(replace(line, start=start, end=end))
    return tuple(result)


def clip_polygon_lines(
    lines: Tuple[GridLine, ...], polygon: QgsGeometry
) -> Tuple[GridLine, ...]:
    """Clip grid lines to a Web Mercator polygon, including its holes."""
    result = []
    for line in clip_lines(lines, polygon.boundingBox()):
        point = (
            (lambda value: QgsPointXY(line.coordinate, value))
            if line.vertical
            else (lambda value: QgsPointXY(value, line.coordinate))
        )
        section = QgsGeometry.fromPolylineXY(
            [point(line.start), point(line.end)]
        )
        clipped = polygon.intersection(section)
        for part in clipped.asGeometryCollection():
            points = part.asPolyline()
            if len(points) < 2:
                continue
            values = [p.y() if line.vertical else p.x() for p in points]
            start, end = min(values), max(values)
            if start < end:
                result.append(replace(line, start=start, end=end))
    return tuple(result)
