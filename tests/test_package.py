from configparser import ConfigParser

import pytest
from desktop_scenarios import (
    failed_startup,
    partial_startup,
    reload_plugin,
    unload_during_export,
)


@pytest.mark.qgis_package
@pytest.mark.qgis_desktop
def test_unload_during_export(installed_plugin, qgis_desktop, tmp_path):
    qgis_desktop.run(unload_during_export, str(tmp_path))


@pytest.mark.qgis_package
@pytest.mark.qgis_desktop
def test_partial_startup_rolls_back_desktop(installed_plugin, qgis_desktop):
    qgis_desktop.run(partial_startup)


@pytest.mark.qgis_package
@pytest.mark.qgis_desktop
def test_startup_failure_and_recovery(installed_plugin, qgis_desktop):
    qgis_desktop.run(failed_startup)


@pytest.mark.qgis_package
def test_installed_package(installed_plugin):
    metadata = ConfigParser()
    metadata.read(installed_plugin / "metadata.txt", encoding="utf-8")
    general = metadata["general"]
    assert general["qgisMinimumVersion"] == "3.32"
    assert general["qgisMaximumVersion"] == "4.99"
    assert general["description[ru]"]
    assert general.getboolean("supportsQt6")
    assert general["user_guide[ru]"].startswith("https://docs.nextgis.ru/")
    assert general["video[ru]"] != general["video"]
    for path in (
        general["icon"],
        "resources_rc.py",
        "i18n/qtiles_ru.qm",
        "features/export/presentation/qtilesdialogbase.ui",
        "assets/components/index.json",
        "LICENSE",
    ):
        assert (installed_plugin / path).stat().st_size > 0


@pytest.mark.qgis_package
@pytest.mark.qgis_desktop
def test_reload_from_zip(installed_plugin, qgis_desktop, tmp_path):
    qgis_desktop.run(reload_plugin, str(installed_plugin), str(tmp_path))
    for viewer, script in (("leaflet", "leaflet.js"), ("openlayers", "ol.js")):
        assert (tmp_path / viewer / "js" / script).stat().st_size > 0
        assert (tmp_path / viewer / "js/viewer.js").stat().st_size > 0
