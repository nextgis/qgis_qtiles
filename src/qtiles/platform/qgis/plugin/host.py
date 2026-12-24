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
from contextlib import ExitStack
from typing import Optional

from ...logging import LogCapture
from .config import PluginInfo, StartupHistory
from .services import ServiceLifecycle
from .startup_diagnostics import FailureNotice, StartupFailure
from .update import ensure_profile_plugin_directory

logger = logging.getLogger(__name__)


class Plugin:
    """The single object QGIS drives, regardless of which services are installed."""

    def __init__(
        self,
        info: PluginInfo,
        cleanup: ExitStack,
        notice: FailureNotice,
        history: StartupHistory,
    ) -> None:
        self._info = info
        self._running: Optional[ServiceLifecycle] = None
        self._cleanup = cleanup
        self._notice = notice
        self._history = history
        self._failure: Optional[StartupFailure] = None
        self._startup_log = ""
        self._closed = False
        self._ready = False

    def configure(self, lifecycle: ServiceLifecycle, startup_log: str) -> None:
        """Attach the configured services and diagnostics captured during composition."""
        self._running = lifecycle
        self._startup_log = startup_log

    @property
    def is_ready(self) -> bool:
        """Return whether initialization succeeded and the session is still active."""
        return self._ready

    def initProcessing(self) -> None:
        """Start shared services without requiring the desktop interface."""
        self._initialize(gui=False)

    def initGui(self) -> None:
        """Start desktop services, reusing any existing Processing session."""
        self._initialize(gui=True)

    def record_failure(
        self, error: Exception, initialization_log: str
    ) -> None:
        """Stop partially started services and retain diagnostics for the desktop notice."""
        self._ready = False
        self._stop_services()
        logs = "\n".join(filter(None, (self._startup_log, initialization_log)))
        restart = self._history.record_failure(error)
        self._failure = StartupFailure(error, logs, restart)

    def unload(self) -> None:
        """Release services, notices and startup resources once, in shutdown order."""
        if self._closed:
            return
        self._closed = True
        self._ready = False
        self._stop_services()
        self._failure = None
        for release in (
            self._notice.close,
            self._cleanup.close,
        ):
            try:
                release()
            except Exception:
                logger.exception(
                    "Could not release %s for %s", release, self._info.package
                )

    def _initialize(self, *, gui: bool) -> None:
        if self._closed:
            return
        if self._failure is not None:
            if gui:
                self._show_failure()
            return
        capture = None
        try:
            if self._running is None:
                return

            capture = LogCapture(logging.getLogger(self._info.package))
            with capture:
                self._running.start(gui=gui)

            if not self._ready:
                self._history.record_success()
                ensure_profile_plugin_directory(self._info.path)
                self._ready = True

        except Exception as error:
            logger.exception("Could not initialize %s", self._info.package)
            self.record_failure(error, capture.text if capture else "")
            if gui:
                self._show_failure()

    def _show_failure(self) -> None:
        try:
            if self._failure is not None:
                self._notice.show(self._failure)
        except Exception:
            logger.exception("Could not show startup failure")

    def _stop_services(self) -> None:
        try:
            running = self._running
            self._running = None
            if running is not None:
                running.stop()
        except Exception:
            logger.exception("Could not unload plugin services")
