import pytest

from qtiles.features.tile_grid.domain.inventory import (
    MAX_LATITUDE,
    SnappedEdges,
    TileBlock,
    TileInventory,
    build_inventory,
    index_range,
    tile_bounds,
)
from qtiles.features.tile_grid.domain.tile import Tile

WORLD = (-180, -MAX_LATITUDE, 180, MAX_LATITUDE)


def test_snapped_tile_excludes_touching_neighbors():
    edges = (
        SnappedEdges.WEST
        | SnappedEdges.SOUTH
        | SnappedEdges.EAST
        | SnappedEdges.NORTH
    )
    bounds = tile_bounds(20, 612345, 345678)
    assert index_range(bounds, 20, edges) == TileBlock(
        20, 612345, 345678, 612345, 345678
    )


def test_source_union_counts_each_tile_once():
    inventory = build_inventory(
        WORLD, 0, 3, [(-180, -85, 10, 85), (-10, -85, 180, 85)]
    )
    assert inventory.counts_by_zoom == {0: 1, 1: 4, 2: 16, 3: 64}
    assert len(set(inventory)) == len(inventory) == 85
    assert not build_inventory(WORLD, 0, 3, [])
    assert set(inventory) == set(build_inventory(WORLD, 0, 3, None))


@pytest.mark.parametrize("tms,rows", [(False, [1, 2, 3]), (True, [6, 5, 4])])
def test_metatiles_preserve_output_addresses(tms, rows):
    inventory = TileInventory((TileBlock(3, 0, 1, 2, 3),), tms)
    expected = {Tile(x, row, 3) for x in range(3) for row in rows}
    assert set(inventory) == expected
    blocks = list(inventory.metatiles(2))
    assert [block.count for block in blocks] == [4, 2, 2, 1]
    assert {tile for block in blocks for tile in block.tiles(tms)} == expected
    assert all(tile in inventory for tile in expected)
