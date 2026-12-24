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
from typing import Optional

from qgis.PyQt.QtGui import QIcon

from ...errors import IconNotFoundError
from .. import svg_icon
from ._catalog import material_export_path
from ._domain import MaterialSymbol, MaterialVariant


def material_icon(
    name: str, *, color: str = "", variant: Optional[MaterialVariant] = None
) -> QIcon:
    """Load a monochrome symbol; an unspecified color follows the application palette."""
    if variant is None and name == MaterialSymbol.DESCRIPTION:
        variant = MaterialVariant(size_dp=24)
    path = material_export_path(
        Path(__file__).with_name("symbols"), name, variant
    )
    if path is None:
        raise IconNotFoundError(name)
    return svg_icon(path, color=color or None, themed=not color)
