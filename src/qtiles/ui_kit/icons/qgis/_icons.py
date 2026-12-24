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

from typing import Any, Optional

from qgis.core import QgsApplication, QgsFields, QgsIconUtils
from qgis.PyQt.QtCore import QFile
from qgis.PyQt.QtGui import QIcon

from .. import checkable_icon


def _qgis_icon_source(icon_name: str) -> Optional[str]:
    resource_paths = [
        f":images/themes/default/{icon_name}",
        f":images/themes/default/propertyicons/{icon_name}",
        f":images/themes/default/console/{icon_name}",
    ]
    for resource_path in resource_paths:
        if QFile(resource_path).exists():
            return resource_path

    return None


def qgis_icon(icon_name: str) -> QIcon:
    """Return a QGIS theme icon by name.

    :param icon_name: Name of the icon.

    :return: QIcon instance for the QGIS theme icon.
    """
    icon = QgsApplication.getThemeIcon(icon_name)
    if not icon.isNull():
        return icon

    resource_path = _qgis_icon_source(icon_name)
    if resource_path is not None:
        return QIcon(resource_path)

    return icon


def qgis_checkable_icon(off_icon_name: str, on_icon_name: str) -> QIcon:
    """Return a QGIS icon with separate off and on states.

    :param off_icon_name: Icon name for the unchecked state.
    :param on_icon_name: Icon name for the checked state.
    :return: QIcon instance with configured states.
    """
    return checkable_icon(qgis_icon(off_icon_name), qgis_icon(on_icon_name))


def field_type_icon(field_type: Any) -> QIcon:
    """Return a QGIS field type icon.

    :param field_type: QGIS field type value.
    :return: QIcon instance for the field type.
    """
    return QgsFields.iconForFieldType(field_type)


def wkb_type_icon(geometry_type: Any) -> QIcon:
    """Return a QGIS geometry type icon.

    :param geometry_type: QGIS WKB geometry type.
    :return: QIcon instance for the geometry type.
    """
    return QgsIconUtils.iconForWkbType(geometry_type)
