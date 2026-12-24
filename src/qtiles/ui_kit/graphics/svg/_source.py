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

from pathlib import Path
from typing import Union

from qgis.PyQt.QtCore import QByteArray, QFile, QIODevice

from ...errors import SvgReadError, SvgSourceTypeError

SvgSource = Union[str, Path, QByteArray, bytes]


def read_svg_source(source: SvgSource) -> QByteArray:
    """Read SVG data from the supplied source."""
    if isinstance(source, QByteArray):
        return QByteArray(source)

    if isinstance(source, bytes):
        return QByteArray(source)

    if isinstance(source, Path):
        return _read_file(str(source))

    if isinstance(source, str):
        return _read_file(source)

    raise SvgSourceTypeError(f"Unsupported SVG source type: {type(source)!r}")


def _read_file(file_path: str) -> QByteArray:
    svg_file = QFile(file_path)

    if not svg_file.open(QIODevice.OpenModeFlag.ReadOnly):
        raise SvgReadError(
            f"Cannot open SVG file '{file_path}': {svg_file.errorString()}"
        )

    try:
        return svg_file.readAll()
    finally:
        svg_file.close()
