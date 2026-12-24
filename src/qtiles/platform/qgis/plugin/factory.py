import logging
from contextlib import ExitStack
from typing import Callable, Optional, Type

from qgis.core import QgsApplication
from qgis.gui import QgisInterface

from ...logging import LogCapture, LoggingSession, LogLevel
from ..logging import QgisLoggerHandler
from ..profiling import PluginProfiler
from .config import PluginInfo, StartupHistory, StartupSettings
from .host import Plugin
from .services import PluginServices, ProcessingService
from .startup_diagnostics import FailureNotice
from .translation import TranslationService

logger = logging.getLogger(__name__)


class PluginFactory:
    """Create a host plugin without importing its implementation before startup."""

    def __init__(
        self,
        info: PluginInfo,
        configure: Callable[[Plugin, QgisInterface, PluginServices], None],
        *,
        settings: Optional[StartupSettings] = None,
        profiler: Optional[PluginProfiler] = None,
        plugin_type: Type[Plugin] = Plugin,
    ) -> None:
        self._info = info
        self._configure = configure
        self._settings = settings
        self._profiler = profiler or PluginProfiler(info.title)
        self._plugin_type = plugin_type

    def create(self, iface: QgisInterface) -> Plugin:
        """Construct the host and capture configuration failures for startup diagnostics."""
        package_logger = logging.getLogger(self._info.package)
        session = LoggingSession(package_logger, logger_level=LogLevel.DEBUG)
        lifetime = ExitStack()
        with ExitStack() as rollback, LogCapture(package_logger) as capture:
            rollback.callback(lifetime.close)
            lifetime.callback(session.unload)
            plugin = self._create(iface, session, capture, lifetime)
            rollback.pop_all()
            return plugin

    def _create(
        self,
        iface: QgisInterface,
        session: LoggingSession,
        capture: LogCapture,
        lifetime: ExitStack,
    ) -> Plugin:
        notice = FailureNotice(iface, self._info.title)
        translations = TranslationService()
        providers = ProcessingService(QgsApplication.processingRegistry)
        services = PluginServices(self._info.path, translations, providers)
        services.translation("i18n", prefix=self._info.package)
        history = StartupHistory(self._info)
        plugin = self._plugin_type(self._info, lifetime, notice, history)

        try:
            session.load(
                lambda: QgisLoggerHandler(self._info.title),
                level=LogLevel.INFO,
            )
            if self._settings is not None:
                settings = self._settings
                history.attach(settings)
                session.set_log_level(settings.log_level)
                disconnect = settings.subscribe_log_level(
                    session.set_log_level
                )
                lifetime.callback(disconnect)
            self._profiler.reset()
            with self._profiler.profile("Configure plugin services"):
                self._configure(plugin, iface, services)
                lifecycle = services.lifecycle()
                plugin.configure(lifecycle, capture.text)
        except Exception as cause:
            logger.exception("Could not start %s", self._info.title)
            plugin.record_failure(cause, capture.text)
        return plugin
