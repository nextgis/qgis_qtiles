import logging
from pathlib import Path

from qgis import utils
from qgis.core import QgsApplication

logger = logging.getLogger(__name__)


def ensure_profile_plugin_directory(plugin_path: Path) -> None:
    # QGIS Plugin Installer treats the last search path as the system root.
    # Updates to bundled plugins are installed in the active profile instead.
    """Ensure the active profile has a plugin directory for updates."""
    home = QgsApplication.qgisSettingsDirPath()
    if not home or not utils.plugin_paths:
        return
    plugins = Path(home) / "python" / "plugins"
    try:
        system = Path(utils.plugin_paths[-1])
        if system.exists() and plugin_path.parent.samefile(system):
            plugins.mkdir(parents=True, exist_ok=True)
    except OSError:
        logger.warning(
            "Could not prepare the profile plugin directory %s for updates",
            plugins,
            exc_info=True,
        )


def show_plugin_updates() -> None:
    """Open the plugin manager on the updates page."""
    from importlib import import_module

    installer = import_module("pyplugin_installer")
    installer.instance().showPluginManagerWhenReady(3)
