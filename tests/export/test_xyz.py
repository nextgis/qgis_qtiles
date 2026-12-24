from unittest.mock import Mock
from urllib.parse import quote

import pytest

pytestmark = pytest.mark.qgis_api


@pytest.mark.parametrize("tms, row", [(False, "{y}"), (True, "{-y}")])
def test_exported_layer_zoom_snapshots(qgis_app, tmp_path, tms, row):
    from qtiles.features.export.domain.formats import TilesWriterMode
    from qtiles.features.export.infrastructure.export_layers import (
        fixed_xyz_layers,
        shared_xyz_zoom_limits,
    )
    from qtiles.features.export.infrastructure.project_layer import (
        project_tileset_source,
    )
    from qtiles.platform.qgis.layers.wms import decode_wms_uri

    source = project_tileset_source(
        TilesWriterMode.DIR,
        tmp_path / "test tiles",
        "Local tiles",
        image_format="PNG",
        tile_size=512,
        min_zoom=0,
        max_zoom=1,
        tms=tms,
    )
    assert source is not None
    assert {"contextualWMSLegend", "dpiMode", "featureCount"}.isdisjoint(
        decode_wms_uri(source.uri)
    )
    layer = source.create_layer()
    assert layer.isValid()
    snapshots = fixed_xyz_layers([layer], 0, 1)
    assert shared_xyz_zoom_limits([layer]) == (0, 1)
    for level in (0, 1):
        assert shared_xyz_zoom_limits(snapshots[level]) == (level, level)
        parameters = decode_wms_uri(snapshots[level][0].source())
        assert parameters["url"].endswith(
            "test%20tiles/tiles/{z}/{x}/" + row + ".png"
        )
        assert float(parameters["tilePixelRatio"]) == 2


def test_mbtiles_wms_provider_uri(qgis_app, tmp_path, monkeypatch):
    from qtiles.features.export.domain.formats import TilesWriterMode
    from qtiles.features.export.infrastructure import project_layer
    from qtiles.platform.qgis.layers.wms import decode_wms_uri

    monkeypatch.setattr(
        project_layer, "_has_raster_driver", lambda name: False
    )
    source = project_layer.project_tileset_source(
        TilesWriterMode.MBTILES,
        tmp_path / "test tiles.mbtiles",
        "Local tiles",
        image_format="PNG",
        tile_size=256,
        min_zoom=1,
        max_zoom=4,
        tms=False,
    )
    assert source is not None
    parameters = decode_wms_uri(source.uri)
    assert parameters["type"] == "mbtiles"
    assert parameters["url"].startswith("mbtiles:")
    assert {"contextualWMSLegend", "dpiMode", "featureCount"}.isdisjoint(
        parameters
    )


@pytest.mark.parametrize(
    "host, restricted",
    [
        ("tile.openstreetmap.org", True),
        ("osm.org", True),
        ("notosm.org", False),
    ],
)
def test_osm_download_policy(qgis_app, host, restricted):
    from qtiles.features.export.infrastructure.restrictions import (
        OpenStreetMapRestriction,
    )

    layer = Mock()
    layer.providerType.return_value = "wms"
    layer.name.return_value = "Base map"
    url = quote(f"https://{host}/{{z}}/{{x}}/{{y}}.png", safe="")
    layer.source.return_value = f"type=xyz&url={url}"
    policy = OpenStreetMapRestriction()
    assert not policy.validate_restriction([layer], 5000)[0]
    assert policy.validate_restriction([layer], 5001)[0] is restricted
