import math
from dataclasses import dataclass
from enum import IntFlag
from typing import Dict, Iterator, List, Optional, Sequence, Tuple, TypeVar

from qtiles.features.tile_grid.domain.tile import Tile

WORLD_WIDTH = 2 * math.pi * 6378137
MAX_LATITUDE = math.degrees(math.atan(math.sinh(math.pi)))
MAX_SELECTABLE_ZOOM = 22
Bounds = Tuple[float, float, float, float]
Coordinate = TypeVar("Coordinate", int, float)


class SnappedEdges(IntFlag):
    """Identify snapped edges in the same order as the geographic bounds."""

    NONE = 0
    WEST = 1
    SOUTH = 2
    EAST = 4
    NORTH = 8


def retain_snapped_edges(
    snapped_edges: SnappedEdges, original: Bounds, updated: Bounds
) -> SnappedEdges:
    """Keep snap state only on edges whose coordinates did not change."""
    unchanged = SnappedEdges.NONE
    for edge, before, after in zip(SnappedEdges, original, updated):
        if before == after:
            unchanged |= edge
    return snapped_edges & unchanged


@dataclass(frozen=True)
class TileBlock:
    """Store an inclusive rectangular range of XYZ indices, without geometry."""

    z: int
    left: int
    top: int
    right: int
    bottom: int

    @property
    def count(self) -> int:
        return (self.right - self.left + 1) * (self.bottom - self.top + 1)

    def tiles(self, tms: bool = False) -> Iterator[Tile]:
        """Yield this block's tiles with XYZ or TMS output row numbers."""
        for x in range(self.left, self.right + 1):
            for y in range(self.top, self.bottom + 1):
                yield Tile(
                    x,
                    (1 << self.z) - 1 - y if tms else y,
                    self.z,
                )


def tile_bounds(z: int, x: int, y: int) -> Bounds:
    """Return geographic tile bounds using the export tile convention."""
    size = 1 << z
    return (
        x / size * 360 - 180,
        math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / size)))),
        (x + 1) / size * 360 - 180,
        math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / size)))),
    )


def index_range(
    bounds: Bounds, z: int, snapped_edges: SnappedEdges = SnappedEdges.NONE
) -> Optional[TileBlock]:
    """Find intersecting tiles, ignoring touches on snapped edges only.

    Binary searches use the same forward boundaries as export, avoiding inverse
    Mercator rounding that can lose or add an entire boundary row at high Z.

    :param snapped_edges: Edges where boundary-only contact is excluded.
    """
    west, south, east, north = bounds
    if (
        not all(math.isfinite(value) for value in bounds)
        or west > east
        or south > north
        or west > 180
        or east < -180
        or south > MAX_LATITUDE
        or north < -MAX_LATITUDE
    ):
        return None
    size = 1 << z

    def search(value: float, latitude: bool, include_equal: bool) -> int:
        left, right = 0, size + 1
        while left < right:
            middle = (left + right) // 2
            boundary = (
                -math.degrees(
                    math.atan(math.sinh(math.pi * (1 - 2 * middle / size)))
                )
                if latitude
                else middle / size * 360 - 180
            )
            if boundary < value or (include_equal and boundary == value):
                left = middle + 1
            else:
                right = middle
        return left

    # XYZ rows increase southward. On a snapped edge, select the tile on the
    # inside of the exact boundary instead of also including its neighbor.
    left = max(
        0,
        search(max(-180, west), False, bool(snapped_edges & SnappedEdges.WEST))
        - 1,
    )
    right = min(
        size - 1,
        search(min(180, east), False, not snapped_edges & SnappedEdges.EAST)
        - 1,
    )
    top = max(
        0,
        search(
            -min(MAX_LATITUDE, north),
            True,
            bool(snapped_edges & SnappedEdges.NORTH),
        )
        - 1,
    )
    bottom = min(
        size - 1,
        search(
            -max(-MAX_LATITUDE, south),
            True,
            not snapped_edges & SnappedEdges.SOUTH,
        )
        - 1,
    )
    if left > right or top > bottom:
        return None
    return TileBlock(z, left, top, right, bottom)


def intersect_blocks(
    first: TileBlock, second: TileBlock
) -> Optional[TileBlock]:
    """Intersect index ranges at the same level."""
    result = TileBlock(
        first.z,
        max(first.left, second.left),
        max(first.top, second.top),
        min(first.right, second.right),
        min(first.bottom, second.bottom),
    )
    return (
        result
        if result.left <= result.right and result.top <= result.bottom
        else None
    )


def merge_intervals(
    intervals: Sequence[Tuple[Coordinate, Coordinate]],
) -> List[Tuple[Coordinate, Coordinate]]:
    """Merge overlapping or adjacent half-open intervals."""
    result: List[Tuple[Coordinate, Coordinate]] = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def union_blocks(blocks: List[TileBlock]) -> Tuple[TileBlock, ...]:
    """Partition a rectangle union into disjoint x-slabs without enumerating cells."""
    if not blocks:
        return ()
    events: Dict[int, List[Tuple[int, bool]]] = {}
    for index, block in enumerate(blocks):
        events.setdefault(block.left, []).append((index, True))
        events.setdefault(block.right + 1, []).append((index, False))
    active = set()
    result = []
    coordinates = sorted(events)
    for position, following in zip(coordinates, coordinates[1:]):
        for index, adding in events[position]:
            if adding:
                active.add(index)
            else:
                active.remove(index)
        for top, bottom in merge_intervals(
            [(blocks[index].top, blocks[index].bottom + 1) for index in active]
        ):
            result.append(
                TileBlock(
                    blocks[0].z, position, top, following - 1, bottom - 1
                )
            )
    return tuple(result)


@dataclass(frozen=True)
class TileInventory:
    """Keep a replayable export snapshot whose memory depends on ranges, not cells.

    :param blocks: Disjoint XYZ ranges, grouped by zoom.
    :param tms: Convert row identities lazily when iterating for TMS export.
    """

    blocks: Tuple[TileBlock, ...]
    tms: bool = False

    def __len__(self) -> int:
        return sum(block.count for block in self.blocks)

    def __iter__(self) -> Iterator[Tile]:
        for block in self.blocks:
            yield from block.tiles(self.tms)

    def metatiles(self, size: int) -> Iterator[TileBlock]:
        """Split disjoint XYZ ranges lazily without rendering unselected tiles."""
        for block in self.blocks:
            for left in range(block.left, block.right + 1, size):
                for top in range(block.top, block.bottom + 1, size):
                    yield TileBlock(
                        block.z,
                        left,
                        top,
                        min(left + size - 1, block.right),
                        min(top + size - 1, block.bottom),
                    )

    def __contains__(self, tile: object) -> bool:
        if not isinstance(tile, Tile):
            return False
        row = (1 << tile.z) - 1 - tile.y if self.tms else tile.y
        return any(
            block.z == tile.z
            and block.left <= tile.x <= block.right
            and block.top <= row <= block.bottom
            for block in self.blocks
        )

    @property
    def counts_by_zoom(self) -> Dict[int, int]:
        counts: Dict[int, int] = {}
        for block in self.blocks:
            counts[block.z] = counts.get(block.z, 0) + block.count
        return counts


def build_inventory(
    extent: Bounds,
    min_zoom: int,
    max_zoom: int,
    sources: Optional[List[Bounds]],
    *,
    snapped_edges: SnappedEdges = SnappedEdges.NONE,
) -> TileInventory:
    """Count/export the same ranges independently of viewport and display density.

    None includes all selected tiles; an empty source list includes none.
    Source rectangles follow the existing layer-extent filtering contract.

    :param snapped_edges: Apply boundary exclusion to the selected extent only.
    """
    if not 0 <= min_zoom <= max_zoom <= 30:
        raise ValueError("Invalid XYZ zoom range")
    blocks: List[TileBlock] = []
    for z in range(min_zoom, max_zoom + 1):
        selection = index_range(extent, z, snapped_edges)
        if selection is None:
            continue
        if sources is None:
            blocks.append(selection)
            continue
        candidates = []
        for source in sources:
            source_range = index_range(source, z)
            if source_range is not None:
                intersection = intersect_blocks(selection, source_range)
                if intersection is not None:
                    candidates.append(intersection)
        blocks.extend(union_blocks(candidates))
    return TileInventory(tuple(blocks))
