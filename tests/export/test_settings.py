import pytest

pytestmark = pytest.mark.qgis_api


@pytest.fixture
def stores(qgis_app, tmp_path, monkeypatch):
    from qgis.core import QgsSettings
    from qgis.PyQt.QtCore import QSettings

    from qtiles.features.export.infrastructure import settings
    from qtiles.platform.qgis import settings as profile

    ini = QSettings.Format.IniFormat
    current = QgsSettings(str(tmp_path / "profile.ini"), ini)
    legacy = QSettings(str(tmp_path / "legacy.ini"), ini)
    monkeypatch.setattr(profile, "QgsSettings", lambda: current)
    monkeypatch.setattr(settings, "QSettings", lambda *args: legacy)
    monkeypatch.setattr(
        settings.ExportSettings, "_ExportSettings__is_updated", False
    )
    return current, legacy


def test_export_profile(stores):
    from qtiles.features.export.domain.formats import ViewerControls
    from qtiles.features.export.infrastructure.settings import ExportSettings

    current, _ = stores
    settings = ExportSettings()
    assert settings.tile_size is None
    assert settings.max_zoom == 18
    assert settings.show_tile_grid is True
    settings.tile_size = 512
    settings.show_tile_grid = False
    settings.viewer_controls = ViewerControls(location=True, zoom=False)
    assert current.value("NextGIS/QTiles/tileSize", type=int) == 512
    assert current.value("NextGIS/QTiles/showTileGrid", type=bool) is False
    assert current.value("NextGIS/QTiles/viewerControls/location", type=bool)
    reopened = ExportSettings()
    assert reopened.viewer_controls == ViewerControls(
        location=True, zoom=False
    )
    assert reopened.tile_size == 512
    reopened.tile_size = None
    assert not current.contains("NextGIS/QTiles/tileSize")
    assert settings.tile_size is None
    current.setValue("NextGIS/QTiles/maxZoom", "invalid")
    assert settings.max_zoom == 18


def test_legacy_export_preferences(stores):
    from qtiles.features.export.domain.formats import ViewerMode
    from qtiles.features.export.infrastructure.settings import ExportSettings

    current, legacy = stores
    legacy.setValue("tileWidth", 256)
    legacy.setValue("minZoom", 1)
    current.setValue("NextGIS/QTiles/minZoom", 5)
    legacy.setValue("write_viewer", True)
    current.setValue("NextGIS/QTiles/publishWebMap", True)
    settings = ExportSettings()
    assert settings.tile_size == 256
    assert settings.min_zoom == 5
    assert not legacy.contains("tileWidth")
    assert settings.viewer_mode == ViewerMode.LEAFLET
    assert settings.web_publication == ViewerMode.WEBMAP
    settings.viewer_mode = ViewerMode.OPENLAYERS
    settings.web_publication = ViewerMode.TMS
    assert current.value("NextGIS/QTiles/viewerMode") == "openlayers"
    assert current.value("NextGIS/QTiles/webPublication") == "tms"
    current.setValue("NextGIS/QTiles/viewerMode", "unknown")
    current.setValue("NextGIS/QTiles/webPublication", "unknown")
    assert settings.viewer_mode == ViewerMode.NONE
    assert settings.web_publication == ViewerMode.WEBMAP


def test_failed_migration_keeps_legacy_values(stores, tmp_path, monkeypatch):
    from qgis.core import QgsSettings
    from qgis.PyQt.QtCore import QSettings

    from qtiles.features.export.infrastructure.settings import ExportSettings
    from qtiles.platform.qgis import settings as profile

    current, legacy = stores
    legacy.setValue("tileWidth", 512)
    blocked = tmp_path / "blocked"
    blocked.write_text("Not a directory", encoding="utf-8")
    broken = QgsSettings(
        str(blocked / "profile.ini"), QSettings.Format.IniFormat
    )
    monkeypatch.setattr(profile, "QgsSettings", lambda: broken)
    ExportSettings()
    assert legacy.value("tileWidth", type=int) == 512

    monkeypatch.setattr(profile, "QgsSettings", lambda: current)
    assert ExportSettings().tile_size == 512
    assert not legacy.contains("tileWidth")
