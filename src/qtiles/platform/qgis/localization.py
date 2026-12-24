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

from datetime import datetime
from typing import Optional

from qgis.core import QgsApplication, QgsSettings
from qgis.PyQt.QtCore import QDate, QLocale, QTime
from qgis.utils import pluginMetadata

from ..errors import QgisError, QtError


def interface_language() -> str:
    """Return the language code of the active QGIS interface translation.

    :return: Lowercase language code without a region or script, or ``en``.
    """
    try:
        application = QgsApplication.instance()
        # Scripts can call initQgis() without setting a UI translation.
        translation = ""
        if isinstance(application, QgsApplication):
            translation = application.translation()
        if QgsApplication.platform() == "qgis_process":
            settings = QgsSettings()
            translation = (
                settings.value("locale/userLocale", "", type=str)
                if settings.value("locale/overrideFlag", False, type=bool)
                else QLocale.system().name()
            )
        if not translation:
            translation = QgsApplication.locale()
    except RuntimeError as error:
        raise QgisError(
            "Could not read the QGIS interface language"
        ) from error
    language = translation.replace("-", "_").partition("_")[0].lower()
    return "en" if language in ("", "c") else language


def plugin_metadata(
    package_name: str, key: str, *, default: Optional[str] = None
) -> Optional[str]:
    """Read plugin metadata in the active QGIS interface language.

    :param package_name: Plugin package registered with QGIS.
    :param key: Base key in the plugin's metadata.txt.
    :param default: Value to return if both entries are missing or blank.
    :return: Localized value, base value, or default, in that order.
    """
    value = pluginMetadata(package_name, f"{key}[{interface_language()}]")
    if value == "__error__" or not value.strip():
        value = pluginMetadata(package_name, key)
    return default if value == "__error__" or not value.strip() else value


def format_datetime(value: Optional[datetime], *, default: str = "") -> str:
    """Format the date and time fields in the short formats used by QGIS.

    :param value: Timestamp to display without a time zone conversion.
    :param default: Text to display when no timestamp is available.
    :return: Formatted date and time, or the default text.
    """
    if value is None:
        return default

    # QGIS sets the Qt default locale from its regional settings.
    regional_locale = QLocale()
    short_format = QLocale.FormatType.ShortFormat
    date = QDate(value.year, value.month, value.day)
    time = QTime(value.hour, value.minute, value.second)
    # Format the fields without interpreting them in a time zone.
    date_text = regional_locale.toString(date, short_format)
    time_text = regional_locale.toString(time, short_format)
    return f"{date_text} {time_text}"


def format_number(
    value: Optional[float], *, precision: int = 2, default: str = ""
) -> str:
    """Format a number with QGIS decimal and digit grouping settings.

    :param value: Integer or floating-point number to display.
    :param precision: Decimal places for floating-point values.
    :param default: Text to display when no number is available.
    :return: Formatted number or the default text.
    """
    if value is None:
        return default

    regional_locale = QLocale()
    try:
        if isinstance(value, int):
            return regional_locale.toString(value)
        return regional_locale.toString(value, "f", precision)
    except OverflowError as error:
        raise QtError("Number or precision is out of Qt's range") from error


def format_currency(amount: Optional[float], *, default: str = "") -> str:
    """Format an amount in the currency of the QGIS regional locale.

    :param amount: Amount already expressed in the locale's currency.
    :param default: Text to display when no amount is available.
    :return: Formatted amount with the local currency symbol, or the default text.
    """
    if amount is None:
        return default

    return QLocale().toCurrencyString(float(amount))


def format_size(size_in_kib: Optional[float], *, default: str = "") -> str:
    """Format a size using localized binary units.

    :param size_in_kib: Size in kibibytes (1024 bytes).
    :param default: Text to display when no size is available.
    :return: Formatted size or the default text.
    """
    if size_in_kib is None:
        return default

    units = (
        QgsApplication.translate("SizeUnits", "KiB"),
        QgsApplication.translate("SizeUnits", "MiB"),
        QgsApplication.translate("SizeUnits", "GiB"),
        QgsApplication.translate("SizeUnits", "TiB"),
    )
    size = float(size_in_kib)
    unit_index = 0
    while size > 1024 and unit_index < len(units) - 1:
        size /= 1024
        unit_index += 1
    precision = 2 if size < 10 else 1
    return f"{format_number(size, precision=precision)} {units[unit_index]}"
