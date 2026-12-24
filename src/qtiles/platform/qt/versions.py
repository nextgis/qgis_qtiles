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

from dataclasses import dataclass

from qgis.PyQt.QtCore import QT_VERSION


@dataclass(frozen=True, order=True)
class QtVersion:
    """Represent an ordered Qt version."""

    major: int
    minor: int
    patch: int = 0


QT_5_15 = QtVersion(5, 15)
QT_6_0 = QtVersion(6, 0)
QT_6_1 = QtVersion(6, 1)
QT_6_2 = QtVersion(6, 2)
QT_6_3 = QtVersion(6, 3)
QT_6_4 = QtVersion(6, 4)
QT_6_5 = QtVersion(6, 5)
QT_6_6 = QtVersion(6, 6)
QT_6_7 = QtVersion(6, 7)
QT_6_8 = QtVersion(6, 8)
QT_6_9 = QtVersion(6, 9)
QT_6_10 = QtVersion(6, 10)
QT_6_11 = QtVersion(6, 11)
QT_6_12 = QtVersion(6, 12)


_QT_VERSION = QtVersion(
    QT_VERSION >> 16, (QT_VERSION >> 8) & 0xFF, QT_VERSION & 0xFF
)


def qt_version() -> QtVersion:
    """Return the Qt version used to build the PyQt bindings."""
    return _QT_VERSION
