import pytest

from qtiles.features.tile_grid.domain.extent import (
    mercator_y_from_latitude,
    translate_extent,
)
from qtiles.features.tile_grid.domain.inventory import MAX_LATITUDE


@pytest.mark.parametrize("snap", [False, True])
def test_move_to_world_edge_preserves_height(snap):
    west, south, east, north = translate_extent(
        (0, 0, 30, 20),
        (0, 0),
        (180, 85),
        (-180, -MAX_LATITUDE, 180, MAX_LATITUDE),
        preserve_tile_height=snap,
    )
    assert (west, east) == (150, 180)
    assert north == pytest.approx(MAX_LATITUDE)
    if snap:
        height = mercator_y_from_latitude(north) - mercator_y_from_latitude(
            south
        )
        assert height == pytest.approx(mercator_y_from_latitude(20))
    else:
        assert north - south == pytest.approx(20)
