from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from qgis.gui import QgisInterface

    from .platform.qgis.plugin import QgisPlugin


def classFactory(iface: "QgisInterface") -> "QgisPlugin":
    try:
        from .plugin.plugin_factory import create_plugin

        return create_plugin(iface)
    except Exception as error:
        from .platform.qgis.plugin.bootstrap import BootstrapFailure
        from .plugin.identity import PLUGIN_NAME

        return BootstrapFailure(iface, PLUGIN_NAME, error)
