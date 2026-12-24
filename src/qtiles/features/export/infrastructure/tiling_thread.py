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
from typing import List, Optional

from qgis.core import (
    QgsMapLayer,
)
from qgis.PyQt.QtCore import (
    QThread,
    pyqtSignal,
)

from qtiles.features.export.infrastructure.options import ExportOptions
from qtiles.features.tile_grid.domain.inventory import (
    TileInventory,
)
from qtiles.shared.exceptions import TileGenerationError, TileGenerationWarning

from .generation import TileGeneration


class TilingThread(QThread):
    """
    Background thread for generating map tiles.
    """

    rangeChanged = pyqtSignal(str, int)
    updateProgress = pyqtSignal()
    processFinished = pyqtSignal()
    processInterrupted = pyqtSignal()
    processError = pyqtSignal()

    def __init__(
        self,
        tiles: TileInventory,
        layers: List[QgsMapLayer],
        options: ExportOptions,
    ) -> None:
        super().__init__()
        self.output_path = options.target
        self._generation = TileGeneration(
            tiles,
            layers,
            options,
            self.rangeChanged.emit,
            self.updateProgress.emit,
        )
        self.error: Optional[TileGenerationError] = None

    @property
    def warning(self) -> Optional[TileGenerationWarning]:
        return self._generation.warning

    @property
    def interrupted(self) -> bool:
        return self._generation.interrupted

    def run(self) -> None:
        try:
            self._generation.run()
        except TileGenerationError as error:
            self.error = error
            self.processError.emit()
            return
        except Exception as error:
            wrapped_error = TileGenerationError(
                log_message="Unexpected error during tile generation.",
                user_message=self.tr("Failed to generate the tile set."),
            )
            wrapped_error.__cause__ = error
            self.error = wrapped_error
            self.processError.emit()
            return
        if self.interrupted:
            self.processInterrupted.emit()
            return

        self.processFinished.emit()

    def finish_processing(self) -> None:
        self._generation.finish_processing()

    def start_export(self) -> None:
        self._generation.move_feedback_to(self)
        self.start()

    def request_stop(self) -> None:
        self._generation.request_stop()
