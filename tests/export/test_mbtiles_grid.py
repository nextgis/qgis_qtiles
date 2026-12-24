import json
import sqlite3
import zlib
from contextlib import closing

from qtiles.external.mbutil import mbutils


def test_grid_data_uses_original_coordinates_before_xyz_flip(tmp_path):
    database = tmp_path / "test.mbtiles"
    with closing(sqlite3.connect(database)) as connection:
        mbutils.mbtiles_setup(connection.cursor())
        connection.execute(
            "INSERT INTO grids VALUES (3, 2, 1, ?)", (zlib.compress(b"{}"),)
        )
        connection.executemany(
            "INSERT INTO grid_data VALUES (?, ?, ?, 'key', ?)",
            [
                (3, 2, 1, '"correct"'),
                (3, 2, 6, '"other row"'),
                (3, 1, 1, '"other column"'),
                (4, 2, 1, '"other zoom"'),
            ],
        )
        connection.commit()
    output = tmp_path / "output"
    mbutils.mbtiles_to_disk(database, output, scheme="xyz", silent=True)
    grid = json.loads((output / "3/2/6.grid.json").read_text())
    assert grid["data"] == {"key": "correct"}
