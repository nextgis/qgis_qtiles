from unittest.mock import Mock
from zipfile import ZipFile

import pytest

pytestmark = pytest.mark.qgis_api


@pytest.mark.parametrize("mode", ["DIR", "ZIP"])
@pytest.mark.parametrize("outcome", ["success", "cancel", "failure"])
def test_export_replacement(qgis_app, tmp_path, monkeypatch, mode, outcome):
    from qgis.core import QgsMapSettings, QgsRectangle

    from qtiles.features.export.domain.formats import (
        TilesWriterMode,
        ViewerMode,
    )
    from qtiles.features.export.infrastructure import rendering
    from qtiles.features.export.infrastructure.options import ExportOptions
    from qtiles.features.export.infrastructure.tiling_thread import (
        TilingThread,
    )
    from qtiles.features.tile_grid.domain.inventory import (
        TileBlock,
        TileInventory,
    )

    iface = Mock()
    iface.mapCanvas.return_value.mapSettings.return_value = QgsMapSettings()
    monkeypatch.setattr(rendering, "iface", iface)
    directory = mode == "DIR"
    target = tmp_path / ("map" if directory else "map.zip")
    if directory:
        target.mkdir()
    previous = target / "original" if directory else target
    previous.write_bytes(b"previous")
    options = ExportOptions(
        writer_mode=TilesWriterMode[mode],
        extent=QgsRectangle(-180, -85, 180, 85),
        min_zoom=0,
        max_zoom=0,
        tile_size=256,
        quality=80,
        dpi=96,
        image_format="PNG",
        output_path=tmp_path if directory else target,
        root_dir="map",
        antialiasing=True,
        is_background_transparent=True,
        tms_convention=False,
        mbtiles_compression=False,
        json_file=True,
        overview=False,
        map_url=False,
        viewer_mode=ViewerMode.NONE,
    )
    worker = TilingThread(
        TileInventory((TileBlock(0, 0, 0, 0, 0),)), [], options
    )
    render = rendering.MetatileRenderer.render

    def render_block(renderer, block):
        if outcome == "failure":
            raise OSError("render failed")
        if outcome == "cancel":
            worker.request_stop()
        return render(renderer, block)

    monkeypatch.setattr(rendering.MetatileRenderer, "render", render_block)
    worker.start_export()
    assert worker.wait(10000)
    worker.finish_processing()
    assert worker.interrupted == (outcome == "cancel")
    if outcome == "failure":
        assert isinstance(worker.error.__cause__, OSError)
    elif worker.error:
        raise worker.error
    assert not list(tmp_path.glob(".qtiles-*"))
    if outcome != "success":
        assert previous.read_bytes() == b"previous"
        assert not (tmp_path / "map.json").exists()
        return
    assert (tmp_path / "map.json").is_file()
    if directory:
        assert (target / "tiles/0/0/0.png").is_file()
        assert not previous.exists()
    else:
        with ZipFile(target) as archive:
            assert any(
                name.endswith("0/0/0.png") for name in archive.namelist()
            )
