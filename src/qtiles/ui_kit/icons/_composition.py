# NextGIS Connect
# Copyright (C) 2026  NextGIS
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or any
# later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.

from typing import Optional

from qgis.PyQt.QtCore import QRect, Qt
from qgis.PyQt.QtGui import QIcon, QIconEngine, QPainter

from ._icon_engine import PaintIconEngine


def checkable_icon(off: QIcon, on: QIcon) -> QIcon:
    """Combine the unchecked and checked artwork into a stateful icon."""
    if on.isNull():
        return off
    return QIcon(_CheckableEngine(off, on))


def overlay_icon(base: QIcon, overlay: QIcon) -> QIcon:
    """Compose two full-frame icon layers at the final paint size."""
    return QIcon(_OverlayEngine(base, overlay))


class _CheckableEngine(PaintIconEngine):
    def __init__(self, off: QIcon, on: QIcon) -> None:
        super().__init__()
        self.off = off
        self.on = on

    def clone(self) -> QIconEngine:
        return _CheckableEngine(self.off, self.on)

    def paint(
        self,
        painter: Optional[QPainter],
        rect: QRect,
        mode: QIcon.Mode,
        state: QIcon.State,
    ) -> None:
        if painter is None:
            return
        icon = self.on if state == QIcon.State.On else self.off
        icon.paint(painter, rect, Qt.AlignmentFlag.AlignCenter, mode, state)


class _OverlayEngine(PaintIconEngine):
    def __init__(self, base: QIcon, overlay: QIcon) -> None:
        super().__init__()
        self.base = base
        self.overlay = overlay

    def clone(self) -> QIconEngine:
        return _OverlayEngine(self.base, self.overlay)

    def paint(
        self,
        painter: Optional[QPainter],
        rect: QRect,
        mode: QIcon.Mode,
        state: QIcon.State,
    ) -> None:
        if painter is None:
            return
        for layer in (self.base, self.overlay):
            layer.paint(
                painter, rect, Qt.AlignmentFlag.AlignCenter, mode, state
            )
