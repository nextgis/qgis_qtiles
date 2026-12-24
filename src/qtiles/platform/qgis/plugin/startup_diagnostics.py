import logging
import traceback
from dataclasses import dataclass
from functools import partial
from html import escape
from typing import Callable, Optional

from qgis.core import Qgis
from qgis.gui import QgisInterface, QgsMessageBarItem
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import QPushButton

from ...nextgis import report_issue
from ...qt.clipboard import Clipboard
from ...qt.qobject import is_qobject_alive

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StartupFailure:
    """Startup exception and captured logs retained for user diagnostics."""

    error: Exception
    logs: str
    suggest_restart: bool = False

    @property
    def message(self) -> str:
        """Return the restart advice or the underlying failure message."""
        if self.suggest_restart:
            # fmt: off
            return QCoreApplication.translate(
                "PluginStartup",
                "Please restart QGIS and try loading the plugin again."
            )
            # fmt: on
        return str(self.error) or type(self.error).__name__

    def diagnostic_text(self) -> str:
        """Include the exception traceback unless already present in the logs."""
        trace = "".join(
            traceback.format_exception(
                type(self.error), self.error, self.error.__traceback__
            )
        ).rstrip()
        if trace in self.logs:
            return self.logs
        return "\n".join(filter(None, (self.logs, trace)))


class FailureNotice:
    """One persistent startup error in the host message bar."""

    def __init__(
        self,
        iface: QgisInterface,
        title: str,
    ) -> None:
        self._iface = iface
        self._title = title
        self._item: Optional[QgsMessageBarItem] = None

    def show(self, failure: StartupFailure) -> None:
        """Present a startup failure in the desktop message bar."""
        if is_qobject_alive(self._item):
            return
        bar = self._iface.messageBar()
        item = bar.createMessage(self._title, escape(failure.message))
        item.setLevel(Qgis.MessageLevel.Critical)
        item.setDuration(0)
        self._add_action(
            item,
            QCoreApplication.translate("PluginStartup", "Let us know"),
            report_issue,
        )
        self._add_action(
            item,
            QCoreApplication.translate("PluginStartup", "Copy logs"),
            partial(self._copy_logs, failure.diagnostic_text()),
        )
        bar.pushItem(item)
        self._item = item

    def close(self) -> None:
        """Remove the notice if its message bar still exists."""
        if self._item is not None and is_qobject_alive(self._item):
            self._iface.messageBar().popWidget(self._item)
        self._item = None

    @staticmethod
    def _add_action(
        item: QgsMessageBarItem, label: str, action: Callable[[], None]
    ) -> None:
        button = QPushButton(label, item)
        button.clicked.connect(partial(FailureNotice._trigger, label, action))
        item.layout().addWidget(button)

    @staticmethod
    def _trigger(
        label: str, action: Callable[[], None], checked: bool = False
    ) -> None:
        try:
            action()
        except Exception:
            logger.exception(
                "Could not execute startup notification action: %s", label
            )

    @staticmethod
    def _copy_logs(logs: str) -> None:
        Clipboard().set_data("text/plain", logs.encode("utf-8"), logs)
