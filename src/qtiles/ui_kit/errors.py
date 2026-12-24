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


class UiKitError(Exception):
    """Report a failure originating in the UI kit."""


class IconError(UiKitError):
    """Report a failure resolving or creating an icon."""


class IconNotFoundError(IconError, FileNotFoundError):
    """Indicate that a required icon is unavailable."""


class AmbiguousIconError(IconError, ValueError):
    """Indicate that several exports match the requested icon variant."""


class InvalidSvgIconError(IconError, ValueError):
    """Indicate that the SVG artwork cannot produce an icon."""


class SvgError(UiKitError):
    """Report a failure in the SVG renderer."""


class SvgReadError(SvgError, OSError):
    """Indicate an unreadable SVG source."""


class SvgArgumentError(SvgError, ValueError):
    """Indicate an invalid SVG transformation argument."""


class SvgSourceTypeError(SvgError, TypeError):
    """Indicate an unsupported SVG source type."""
