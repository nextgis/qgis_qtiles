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

from qgis.PyQt.QtGui import QIcon

from . import svg_icon

_NEXTGIS_LOGO_ICON = rb'<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" id="svg2" x="0" y="0" viewBox="3.2 1.9 20.1 20.5"><style>.st0{fill:#231f20}</style><g id="layer1" transform="translate(0 -924.362)"><path id="path4131-1" d="m15.5 939.3-1.6 2.3 3.4 5.2h5.9l-3.4-4.8-3.1-4.5z" class="st0"/><path id="path4131" d="m8.9 946.8 7.2-10.2-7.2-10.2H3.2l7.2 10.3-7.1 10.2h5.6z" style="fill:#176fc1"/><path id="path4131-1-1" d="m15.8 928.9-1.9 2.7 2.8 4 6.5-9.3h-5.6z" class="st0"/></g></svg> '


def nextgis_logo() -> QIcon:
    """Return the NextGIS logo for the requested presentation."""
    return svg_icon(_NEXTGIS_LOGO_ICON)
