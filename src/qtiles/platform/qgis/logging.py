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

import html
import logging
from typing import TYPE_CHECKING, Optional

from qgis.core import Qgis, QgsApplication

from ..errors import PlatformCapabilityUnavailableError, QgisError
from ..logging import LogLevel
from . import capabilities

if TYPE_CHECKING:
    from qgis.gui import QgisInterface


def map_logging_level_to_qgis(
    level: int, *, success: bool = False
) -> Qgis.MessageLevel:
    """Map a Python logging level to a QGIS message level.

    :param level: Python logging level.
    :param success: Display an informational record as a success in QGIS.
    :return: Matching QGIS message level.
    """
    if level >= LogLevel.ERROR:
        return Qgis.MessageLevel.Critical
    if level >= LogLevel.WARNING:
        return Qgis.MessageLevel.Warning
    if level == LogLevel.INFO and success:
        return Qgis.MessageLevel.Success
    if level >= LogLevel.DEBUG:
        return Qgis.MessageLevel.Info

    return Qgis.MessageLevel.NoLevel


def map_qgis_level_to_logging(level: Qgis.MessageLevel) -> Optional[LogLevel]:
    """Map a QGIS message level to a Python logging level.

    :param level: QGIS message level.
    :return: Matching logging level, or ``None`` if there is no level.
    """
    if level == Qgis.MessageLevel.Critical:
        return LogLevel.ERROR
    if level == Qgis.MessageLevel.Warning:
        return LogLevel.WARNING
    if level in (Qgis.MessageLevel.Info, Qgis.MessageLevel.Success):
        return LogLevel.INFO

    return None


def open_message_log(iface: "QgisInterface", tag: str) -> None:
    """Open the QGIS log viewer, selecting the given tab if supported.

    :param iface: QGIS interface supplied by the host.
    :param tag: Name of the log tab to select when supported.
    :raises QgisError: If the log viewer cannot be opened.
    """
    try:
        if capabilities.has_message_log_tab_selection():
            iface.openMessageLog(tag)
        else:
            iface.openMessageLog()
    except RuntimeError as error:
        raise QgisError("Could not open the QGIS message log") from error


class QgisLoggerHandler(logging.Handler):
    """Send Python logging records to a QGIS message log tab."""

    def __init__(self, tag: str) -> None:
        super().__init__()
        self._tag = tag

    def emit(self, record: logging.LogRecord) -> None:
        """Emit a log record to the QGIS message log.

        :param record: Log record to emit.
        """
        try:
            message_log = QgsApplication.messageLog()
            if message_log is None:
                raise PlatformCapabilityUnavailableError(
                    "The QGIS message log is unavailable"
                )
            level = map_logging_level_to_qgis(
                record.levelno, success=getattr(record, "qgis_success", False)
            )
            message = self.format(record)
            if record.levelno == LogLevel.DEBUG:
                message = f"[DEBUG]    {message}"
            message_log.logMessage(
                self._process_html(message), self._tag, level
            )
        except Exception:
            # A logging failure must not mask the error being reported.
            self.handleError(record)

    def _process_html(self, message: str) -> str:
        """Process a message for QGIS log HTML handling.

        :param message: Log message.
        :return: Processed log message.
        """
        message = message.replace(" ", "\u00a0")

        if not capabilities.has_escaped_message_log():
            return html.escape(message)

        return message
