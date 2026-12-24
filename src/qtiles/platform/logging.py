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
from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, List, Optional


class LogLevel(IntEnum):
    """Define the logging levels used by the platform."""

    DEBUG = logging.DEBUG
    INFO = logging.INFO
    WARNING = logging.WARNING
    ERROR = logging.ERROR
    CRITICAL = logging.CRITICAL


@dataclass(frozen=True)
class _LoggingConfiguration:
    handler: logging.Handler
    previous_level: int
    previous_propagate: bool


class LoggingSession:
    """Manage an output handler and restore the logger's settings on unload."""

    def __init__(
        self, logger: logging.Logger, *, logger_level: LogLevel
    ) -> None:
        """Create a session for the given logger.

        :param logger: Logger to configure for this session.
        :param logger_level: Minimum level of records the logger produces
            while the session is loaded, independently of the output handler.
        """
        self._logger = logger
        self._logger_level = logger_level
        self._configuration: Optional[_LoggingConfiguration] = None

    def load(
        self,
        handler_factory: Callable[[], logging.Handler],
        *,
        level: LogLevel,
    ) -> None:
        """Attach an output handler without propagating to ancestor loggers.

        If already loaded, update the output threshold on the existing handler.

        :param handler_factory: Create the handler owned by the session.
        :param level: Minimum level accepted by the output handler.
        """
        if self._configuration is not None:
            self.set_log_level(level)
            return

        handler = handler_factory()
        configuration = _LoggingConfiguration(
            handler, self._logger.level, self._logger.propagate
        )
        try:
            handler.setLevel(level.value)
            self._logger.addHandler(handler)
            self._logger.setLevel(self._logger_level.value)
        except Exception:
            self._logger.removeHandler(handler)
            handler.close()
            raise

        self._logger.propagate = False
        self._configuration = configuration

    def set_log_level(self, level: LogLevel) -> None:
        """Set the minimum level of the active output handler."""
        if self._configuration is not None:
            self._configuration.handler.setLevel(level.value)

    def unload(self) -> None:
        """Detach and close the owned handler and restore logger settings."""
        if self._configuration is None:
            return

        configuration = self._configuration
        self._configuration = None
        self._logger.removeHandler(configuration.handler)
        self._logger.propagate = configuration.previous_propagate
        self._logger.setLevel(configuration.previous_level)
        configuration.handler.close()


class _CaptureHandler(logging.Handler):
    def __init__(self, level: LogLevel, formatter: logging.Formatter) -> None:
        super().__init__(level=level.value)
        self._messages: List[str] = []
        self.setFormatter(formatter)

    @property
    def text(self) -> str:
        """Return the log messages collected so far."""
        self.acquire()
        try:
            return "\n".join(self._messages)
        finally:
            self.release()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._messages.append(self.format(record))
        except Exception:
            self.handleError(record)


class LogCapture:
    """Collect formatted records from a logger within a context.

    The capture uses an additional handler and respects the logger's existing
    level. Captured text is available during and after the context.
    """

    def __init__(
        self,
        logger: logging.Logger,
        *,
        level: LogLevel = LogLevel.DEBUG,
        formatter: Optional[logging.Formatter] = None,
    ) -> None:
        """Create a capture for the given logger.

        :param logger: Logger to attach the capture handler to.
        :param level: Minimum level accepted by the capture handler.
        :param formatter: Record formatter; by default, include a timestamp,
            level name, and message.
        """
        if formatter is None:
            formatter = logging.Formatter(
                "%(asctime)s     %(levelname)-8s %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S",
            )
        self._handler = _CaptureHandler(level, formatter)
        self._logger = logger

    @property
    def text(self) -> str:
        """Return the log messages collected so far."""
        return self._handler.text

    def __enter__(self) -> "LogCapture":  # noqa: PYI034
        self._logger.addHandler(self._handler)
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self._logger.removeHandler(self._handler)
        self._handler.close()
