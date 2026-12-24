# ******************************************************************************
#
# QTiles
# ---------------------------------------------------------
# Generates tiles from QGIS project
#
# Copyright (C) 2012-2022 NextGIS (info@nextgis.com)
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

from contextlib import ExitStack
from typing import Optional

from qgis.gui import QgisInterface
from qgis.PyQt.QtCore import (
    QCoreApplication,
)
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QMenu

from qtiles import resources_rc  # noqa: F401
from qtiles.features.export.presentation.dialog import QTilesDialog
from qtiles.plugin.about import open_about
from qtiles.plugin.identity import PLUGIN_NAME
from qtiles.plugin.profiling import profiler
from qtiles.ui_kit.icons.qgis import qgis_icon


class QTilesDesktop:
    """Own the desktop actions and the active export dialog."""

    def __init__(self, iface: QgisInterface) -> None:
        self.iface = iface
        self.qtiles_dialog: Optional[QTilesDialog] = None

    def start(self, gui: ExitStack) -> None:
        self.__action_run = QAction(
            PLUGIN_NAME,
            self.iface.mainWindow(),
        )
        gui.callback(self.__action_run.deleteLater)
        self.__action_run.setIcon(QIcon(":/plugins/qtiles/icons/qtiles.svg"))
        self.__action_run.setWhatsThis(
            QCoreApplication.translate(
                "QTiles", "Generate tiles from current project"
            )
        )
        self.__action_run.triggered.connect(self.run)

        self.iface.registerMainWindowAction(self.__action_run, "Shift+T")
        gui.callback(self.iface.unregisterMainWindowAction, self.__action_run)

        self.__action_about = QAction(
            QCoreApplication.translate("QTiles", "About NextGIS QTiles…"),
            self.iface.mainWindow(),
        )
        gui.callback(self.__action_about.deleteLater)
        self.__action_about.setIcon(qgis_icon("mActionPropertiesWidget.svg"))
        self.__action_about.setWhatsThis(self.__action_about.text())
        self.__action_about.triggered.connect(self.about)

        self.__qtiles_menu = QMenu(PLUGIN_NAME)
        gui.callback(self.__qtiles_menu.deleteLater)
        self.__qtiles_menu.setIcon(QIcon(":/plugins/qtiles/icons/qtiles.svg"))

        self.__qtiles_menu.addAction(self.__action_run)
        self.__qtiles_menu.addAction(self.__action_about)

        raster_menu = self.iface.rasterMenu()
        if raster_menu is None:
            raise RuntimeError("QGIS raster menu is unavailable")
        raster_menu.addMenu(self.__qtiles_menu)
        gui.callback(raster_menu.removeAction, self.__qtiles_menu.menuAction())

        toolbar_title = QCoreApplication.translate(
            "QTiles", "NextGIS QTiles Toolbar"
        )
        self.__qtiles_toolbar = self.iface.addToolBar(toolbar_title)
        if self.__qtiles_toolbar is None:
            raise RuntimeError("Could not create the QTiles toolbar")
        gui.callback(self.__qtiles_toolbar.deleteLater)
        gui.callback(self.__qtiles_toolbar.hide)
        self.__qtiles_toolbar.setObjectName("QTilesToolbar")
        self.__qtiles_toolbar.addAction(self.__action_run)
        self.__qtiles_toolbar.setToolTip(toolbar_title)

        self.__show_help_action = QAction(
            QIcon(":/plugins/qtiles/icons/qtiles.svg"),
            PLUGIN_NAME,
        )
        gui.callback(self.__show_help_action.deleteLater)
        self.__show_help_action.triggered.connect(self.about)
        self.__plugin_help_menu = self.iface.pluginHelpMenu()
        if self.__plugin_help_menu is None:
            raise RuntimeError("QGIS plugin help menu is unavailable")
        self.__plugin_help_menu.addAction(self.__show_help_action)
        gui.callback(
            self.__plugin_help_menu.removeAction, self.__show_help_action
        )
        gui.callback(self._close_dialog)

    def _close_dialog(self) -> None:
        if self.qtiles_dialog is not None:
            self.qtiles_dialog.shutdown()

    def _dialog_finished(self) -> None:
        dialog = self.qtiles_dialog
        self.qtiles_dialog = None
        if dialog is not None:
            dialog.deleteLater()

    def run(self) -> None:
        """
        Show the main QTiles dialog.

        Ensures that only a single non-modal instance of the dialog exists.

        :return: None
        """
        if self.qtiles_dialog is None:
            with profiler.profile("Create export dialog"):
                self.qtiles_dialog = QTilesDialog(self.iface)
            self.qtiles_dialog.finished.connect(self._dialog_finished)
            self.qtiles_dialog.show()
        else:
            self.qtiles_dialog.raise_()
            self.qtiles_dialog.activateWindow()

    def about(self):
        open_about(self.iface.mainWindow())
