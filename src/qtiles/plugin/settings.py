from functools import partial
from typing import Callable, ClassVar
from weakref import WeakValueDictionary

from qgis.PyQt.QtCore import QObject, pyqtBoundSignal, pyqtSignal

from qtiles.platform.logging import LogLevel
from qtiles.platform.qgis.plugin.config import LastLaunch
from qtiles.platform.qgis.settings import (
    Setting,
    SettingsGroup,
    setting,
)
from qtiles.platform.qt.qobject import disconnect_connection


class _SettingsEvents(QObject):
    log_level_changed = pyqtSignal(object, arguments=["log_level"])


class PluginSettings(SettingsGroup):
    """Startup history and logging preferences in the QTiles profile."""

    last_started_version = setting("other/lastStartedVersion", "")
    did_last_launch_fail = setting("other/didLastLaunchFail", False)
    _log_level = Setting(
        "other/debugLogsEnabled",
        True,
        decode=lambda enabled: LogLevel.DEBUG if enabled else LogLevel.INFO,
        encode=lambda level: level == LogLevel.DEBUG,
    )
    _group_events: ClassVar["WeakValueDictionary[str, _SettingsEvents]"] = (
        WeakValueDictionary()
    )

    def __init__(self, group: str) -> None:
        super().__init__(group)
        events = self._group_events.get(group)
        if events is None:
            events = _SettingsEvents()
            self._group_events[group] = events
        self._events = events

    @property
    def log_level_changed(self) -> pyqtBoundSignal:
        """Expose notifications shared by settings instances."""
        return self._events.log_level_changed

    @property
    def log_level(self) -> LogLevel:
        """Read or update the logging threshold for the active profile."""
        return self._log_level

    @log_level.setter
    def log_level(self, log_level: LogLevel) -> None:
        """Read or update the logging threshold for the active profile."""
        if log_level not in (LogLevel.DEBUG, LogLevel.INFO):
            raise ValueError("QTiles supports debug and info log levels")
        previous = self._log_level
        self._log_level = log_level
        if previous != log_level:
            self.log_level_changed.emit(log_level)

    def subscribe_log_level(
        self, listener: Callable[[LogLevel], None]
    ) -> Callable[[], None]:
        """Subscribe to threshold changes and return a disconnect callback."""
        connection = self.log_level_changed.connect(listener)
        return partial(disconnect_connection, connection)

    def last_launch(self) -> LastLaunch:
        """Read the last version and failure flag together."""
        return LastLaunch(self.last_started_version, self.did_last_launch_fail)

    def record_launch(self, *, failed: bool, version: str = "") -> None:
        """Persist the startup outcome for the next plugin session."""
        self.did_last_launch_fail = failed
        if version:
            self.last_started_version = version
