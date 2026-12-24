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

import logging
from typing import Optional

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices

from .qgis.localization import interface_language

logger = logging.getLogger(__name__)


def nextgis_domain(subdomain: Optional[str] = None) -> str:
    """Return a localized NextGIS domain URL.

    :param subdomain: Optional subdomain prefix.
    :return: Localized NextGIS domain URL.
    """
    language = interface_language()
    region = "ru" if language in ("be", "kk", "ky", "ru", "uk") else "com"
    if subdomain is None:
        subdomain = ""
    elif not subdomain.endswith("."):
        subdomain += "."
    return f"https://{subdomain}nextgis.{region}"


def utm_tags(utm_medium: str, *, utm_campaign: str = "constant") -> str:
    """Return the UTM query string for a plugin link.

    :param utm_medium: UTM medium value.
    :param utm_campaign: UTM campaign value.
    :return: UTM parameters with the current interface language.
    """
    return (
        f"utm_source=qgis_plugin&utm_medium={utm_medium}"
        f"&utm_campaign={utm_campaign}&utm_term={__package__.rsplit('.', 1)[0]}"
        f"&utm_content={interface_language()}"
    )


def create_web_gis_url() -> str:
    """Return the Web GIS creation page with the plugin's attribution."""
    return f"https://my.nextgis.com/?{utm_tags('start')}"


def report_issue() -> None:
    """Open the localized NextGIS bug report form."""
    url = QUrl(f"{nextgis_domain()}/bugreport/?{utm_tags('error')}")
    if not QDesktopServices.openUrl(url):
        logger.error("Could not open the NextGIS bug report form")
