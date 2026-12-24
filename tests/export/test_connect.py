from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.qgis_api


@pytest.mark.parametrize(
    "mode,wms_id,expected",
    [
        ("NONE", None, 7),
        ("WEBMAP", None, 7),
        ("TMS", None, 7),
        ("WMS", 12, 12),
        ("WMS", None, None),
    ],
)
def test_project_resource(qgis_app, mode, wms_id, expected):
    from tempfile import TemporaryDirectory

    from qgis.PyQt.QtCore import QPersistentModelIndex

    from qtiles.features.export.domain.formats import ViewerMode
    from qtiles.features.export.infrastructure.connect import (
        WebPublication,
        WebTarget,
    )

    staging = TemporaryDirectory()
    with staging:
        publication = WebPublication(
            WebTarget(QPersistentModelIndex(), "sandbox"),
            "Example",
            (-180, -85, 180, 85),
            ViewerMode[mode],
            staging,
        )
        assert publication.project_resource_id(7, wms_id) is None
        publication.add_to_project = True
        assert publication.project_resource_id(7, wms_id) == expected


@pytest.mark.parametrize(
    "version,enabled,action",
    [
        ("__error__", False, "Install NextGIS Connect 4.x"),
        ("3.9.9", True, "Update NextGIS Connect"),
        ("4.2.4", False, "Enable the NextGIS Connect plugin"),
        ("5.0", True, "Update QTiles"),
        ("v5.0.0-beta.1", False, "Update QTiles"),
        ("10.1", True, "Update QTiles"),
        ("unknown", True, "Check the installed version"),
    ],
)
def test_unavailable_connect(qgis_app, monkeypatch, version, enabled, action):
    from qtiles.features.export.infrastructure import connect

    registry = SimpleNamespace(
        available_plugins=[],
        pluginMetadata=lambda package, field: version,
        isPluginLoaded=lambda package: enabled,
    )
    monkeypatch.setattr(connect, "utils", registry)
    monkeypatch.setattr(connect, "translate_web", lambda text: text)
    status = connect.connection_status()
    assert status.model is None
    assert status.message.startswith(action)


def test_recheck_connect_after_activation(qgis_app, monkeypatch):
    from qgis.PyQt.QtCore import QObject

    from qtiles.features.export.infrastructure import connect

    class Model(QObject):
        connection_id = "test"
        is_connected = False
        is_ngw_version_supported = True

        def _startJob(self):
            pytest.fail("Checking availability must not start a job")

    plugins = {}
    registry = SimpleNamespace(
        pluginMetadata=lambda package, field: "4.2.4",
        isPluginLoaded=lambda package: package in plugins,
        plugins=plugins,
    )
    monkeypatch.setattr(connect, "utils", registry)
    monkeypatch.setattr(connect, "translate_web", lambda text: text)
    assert connect.connection_status().message.startswith("Enable")
    plugin = SimpleNamespace()
    plugins["nextgis_connect"] = plugin
    assert "not ready" in connect.connection_status().message
    plugin.resource_model = Model()
    assert connect.connection_status().message.startswith("Configure")
    plugin.resource_model.is_connected = True
    assert connect.connection_status().model is plugin.resource_model
    plugins.clear()
    assert connect.connection_status().message.startswith("Enable")
