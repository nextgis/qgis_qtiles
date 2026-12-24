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

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QIcon, QPainter, QPaintEvent
from qgis.PyQt.QtWidgets import QSizePolicy, QWidget


class IconWidget(QWidget):
    """Display a QIcon centered at its logical size."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._icon = QIcon()
        self._size = QSize(24, 24)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def setIcon(self, icon: QIcon) -> None:
        """Replace the displayed icon and repaint the widget."""
        self._icon = QIcon(icon)
        self.update()

    def setIconSize(self, size: QSize) -> None:
        """Set the requested size of the icon in logical pixels."""
        self._size = QSize(size)
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        """Return the space requested for the icon."""
        return QSize(self._size)

    def paintEvent(self, event: Optional[QPaintEvent]) -> None:
        """Render the icon inside the widget bounds."""
        rect = self.contentsRect()
        target = self.style().alignedRect(
            self.layoutDirection(),
            Qt.AlignmentFlag.AlignCenter,
            self._size.boundedTo(rect.size()),
            rect,
        )
        painter = QPainter(self)
        try:
            mode = (
                QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
            )
            self._icon.paint(
                painter, target, Qt.AlignmentFlag.AlignCenter, mode
            )
        finally:
            painter.end()
