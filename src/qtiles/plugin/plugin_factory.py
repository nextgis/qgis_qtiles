# -*- coding: utf-8 -*-

# ******************************************************************************
#
# QTiles
# ---------------------------------------------------------
# Generates tiles from QGIS project
#
# Copyright (C) 2012-2014 NextGIS (info@nextgis.org)
#
# This source is free software; you can redistribute it and/or modify it under
# the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 2 of the License, or (at your option)
# any later version.
#
# This code is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.
#
# A copy of the GNU General Public License is available on the World Wide Web
# at <http://www.gnu.org/licenses/>. You can also obtain it by writing
# to the Free Software Foundation, 51 Franklin Street, Suite 500 Boston,
# MA 02110-1335 USA.
#
# ******************************************************************************


from pathlib import Path

from qgis.gui import QgisInterface

from qtiles.platform.qgis.plugin.config import PluginInfo
from qtiles.platform.qgis.plugin.factory import PluginFactory
from qtiles.platform.qgis.plugin.host import Plugin
from qtiles.platform.qgis.plugin.services import PluginServices
from qtiles.plugin.identity import (
    COMPANY_NAME,
    PACKAGE_NAME,
    PLUGIN_NAME,
    PLUGIN_SETTINGS_NAME,
)
from qtiles.plugin.profiling import profiler
from qtiles.plugin.settings import PluginSettings


def _configure(
    plugin: Plugin, iface: QgisInterface, services: PluginServices
) -> None:
    from qtiles.plugin.desktop import QTilesDesktop

    services.desktop(QTilesDesktop(iface).start)


def create_plugin(iface: QgisInterface) -> Plugin:
    info = PluginInfo(PACKAGE_NAME, PLUGIN_NAME, Path(__file__).parents[1])
    settings = PluginSettings(f"{COMPANY_NAME}/{PLUGIN_SETTINGS_NAME}")
    return PluginFactory(
        info, _configure, settings=settings, profiler=profiler
    ).create(iface)
