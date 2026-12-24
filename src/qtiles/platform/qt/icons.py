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

from qgis.PyQt.QtCore import QSize

from .versions import QT_6_8, qt_version


def icon_engine_pixel_size(size: QSize, scale: float) -> QSize:
    """Return the physical size requested by QIconEngine.scaledPixmap."""
    # Before Qt 6.8 the engine already receives the size in device pixels.
    return size * scale if qt_version() >= QT_6_8 else size
