import logging
import traceback
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from qgis.gui import QgisInterface

    from .startup_diagnostics import FailureNotice


class BootstrapFailure:
    """Keep the host callbacks available even if the startup infrastructure fails to import."""

    def __init__(
        self,
        iface: "QgisInterface",
        title: str,
        error: Exception,
    ) -> None:
        self._iface = iface
        self._title = title
        self._error = error
        self._notice: Optional[FailureNotice] = None
        # The factory may not have imported far enough to attach its log handler.
        try:
            from qgis.core import Qgis, QgsMessageLog

            details = "".join(
                traceback.format_exception(
                    type(error), error, error.__traceback__
                )
            )
            QgsMessageLog.logMessage(
                details, title, Qgis.MessageLevel.Critical
            )
        except Exception:
            logging.getLogger(__name__).error(
                "Could not bootstrap %s",
                title,
                exc_info=(type(error), error, error.__traceback__),
            )

    def initGui(self) -> None:
        """Present the captured bootstrap error when the desktop is available."""
        try:
            from .startup_diagnostics import (
                FailureNotice,
                StartupFailure,
            )

            if self._notice is None:
                self._notice = FailureNotice(self._iface, self._title)
            self._notice.show(StartupFailure(self._error, ""))
        except Exception:
            logging.getLogger(__name__).exception(
                "Could not display bootstrap failure"
            )

    def initProcessing(self) -> None:
        """Leave Processing providers unregistered after a bootstrap failure."""

    def unload(self) -> None:
        """Dismiss any diagnostics created after the bootstrap failure."""
        try:
            if self._notice is not None:
                self._notice.close()
        except Exception:
            logging.getLogger(__name__).exception(
                "Could not close bootstrap failure notice"
            )
