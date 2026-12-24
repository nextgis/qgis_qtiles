import logging
from configparser import ConfigParser, Error
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Protocol

from ...logging import LogLevel

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PluginInfo:
    """Identity and resource directory available even if import fails."""

    package: str
    title: str
    path: Path

    def installed_version(self) -> str:
        """Return the metadata version or an empty string when unavailable."""
        metadata = self.path / "metadata.txt"
        parser = ConfigParser(interpolation=None)
        try:
            with metadata.open(encoding="utf-8") as source:
                parser.read_file(source)
            return parser.get("general", "version").strip()
        except (OSError, UnicodeError, Error):
            logger.warning(
                "Could not read installed version from %s", metadata
            )
            return ""


@dataclass(frozen=True)
class LastLaunch:
    """Most recently recorded plugin version and startup outcome."""

    version: str
    failed: bool


class StartupSettings(Protocol):
    """Persist startup history and notify listeners of logging changes."""

    @property
    def log_level(self) -> LogLevel:
        """Return the configured startup logging threshold."""
        ...

    def subscribe_log_level(
        self, listener: Callable[[LogLevel], None]
    ) -> Callable[[], None]:
        """Register a listener and return a callable that disconnects it."""
        ...

    def last_launch(self) -> LastLaunch:
        """Return the persisted startup outcome."""
        ...

    def record_launch(self, *, failed: bool, version: str = "") -> None:
        """Record the outcome and the installed version when available."""
        ...


class StartupHistory:
    """Record host startup outcomes against the version preceding this run."""

    def __init__(self, info: PluginInfo) -> None:
        self._info = info
        self._settings: Optional[StartupSettings] = None
        self._previous_version = ""

    def attach(self, settings: StartupSettings) -> None:
        """Capture the version preceding this session."""
        self._previous_version = settings.last_launch().version
        self._settings = settings

    def record_success(self) -> None:
        """Persist the installed version after successful initialization."""
        if self._settings is None:
            return
        version = self._info.installed_version()
        self._settings.record_launch(failed=False, version=version)

    def record_failure(self, error: Exception) -> bool:
        """Record failure and report whether a restart may help."""
        if self._settings is None:
            return False
        try:
            current = self._info.installed_version()
            updated = bool(
                self._previous_version
                and current
                and self._previous_version != current
            )
            restart = not self._settings.last_launch().failed and (
                updated or isinstance(error, ImportError)
            )
            self._settings.record_launch(failed=True)
            return restart
        except Exception:
            logger.exception("Could not record startup failure")
            return False
