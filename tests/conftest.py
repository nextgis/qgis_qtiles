import hashlib
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def plugin_zip(tmp_path_factory):
    output = tmp_path_factory.mktemp("package")
    subprocess.run(
        ["qgsmith", "pack", "--output", str(output)],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )
    (archive,) = output.glob("qtiles-*.zip")
    return archive


@pytest.fixture
def installed_plugin(qgis_profile, plugin_zip):
    digest = hashlib.sha256(plugin_zip.read_bytes()).hexdigest()
    plugin = qgis_profile.install_zip(plugin_zip, sha256=digest)
    assert plugin.plugin_id == "qtiles"
    assert plugin_zip.name == f"qtiles-{plugin.version}.zip"
    return qgis_profile.plugins / plugin.plugin_id
