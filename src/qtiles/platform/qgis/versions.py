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

from qgis.core import Qgis


@dataclass(frozen=True, order=True)
class QgisVersion:
    """Represent an ordered QGIS version."""

    major: int
    minor: int
    patch: int = 0


QGIS_3_30 = QgisVersion(3, 30)
QGIS_3_32 = QgisVersion(3, 32)
QGIS_3_34 = QgisVersion(3, 34)
QGIS_3_36 = QgisVersion(3, 36)
QGIS_3_38 = QgisVersion(3, 38)
QGIS_3_40 = QgisVersion(3, 40)
QGIS_3_42 = QgisVersion(3, 42)
QGIS_3_42_2 = QgisVersion(3, 42, 2)
QGIS_3_44 = QgisVersion(3, 44)
QGIS_4_0 = QgisVersion(4, 0)
QGIS_4_2 = QgisVersion(4, 2)
QGIS_4_4 = QgisVersion(4, 4)


def _read_qgis_version() -> QgisVersion:
    major, remainder = divmod(Qgis.versionInt(), 10000)
    minor, patch = divmod(remainder, 100)
    return QgisVersion(major, minor, patch)


_QGIS_VERSION = _read_qgis_version()


def qgis_version() -> QgisVersion:
    """Return the QGIS version detected at import time."""
    return _QGIS_VERSION
