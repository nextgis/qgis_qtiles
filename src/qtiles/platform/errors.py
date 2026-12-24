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


class PlatformError(Exception):
    """Represent a failure reported by a platform adapter."""


class PlatformCapabilityUnavailableError(PlatformError, RuntimeError):
    """Indicate that the runtime lacks a required platform capability."""


class PlatformArgumentError(PlatformError, ValueError):
    """Indicate an invalid platform operation argument."""


class FilesystemError(PlatformError):
    """Report a filesystem or file manager operation failure."""


class GdalError(PlatformError):
    """Report a GDAL or OGR operation failure."""


class QgisError(PlatformError):
    """Report a failure at the QGIS API boundary."""


class QtError(PlatformError):
    """Report a failure at the Qt API boundary."""


class QtEnumTypeError(QtError, TypeError):
    """Indicate a Qt enum without an integer value."""


class SqliteSchemaError(PlatformError):
    """Report a failure while inspecting a SQLite schema."""


class XmlError(PlatformError):
    """Report a failure while reading or writing XML."""


class XmlParseError(XmlError):
    """Report malformed XML."""


class VersionParseError(PlatformArgumentError):
    """Report an invalid version string."""
