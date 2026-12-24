import re
import uuid
from html import escape
from typing import List, Optional, cast

from qgis.core import Qgis
from qgis.gui import QgisInterface, QgsMessageBar, QgsMessageBarItem
from qgis.PyQt.QtCore import QObject, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QWidget,
)
from qgis.utils import iface as qgis_iface

from qtiles.platform.nextgis import report_issue, utm_tags
from qtiles.platform.qgis.localization import plugin_metadata
from qtiles.platform.qgis.logging import (
    map_qgis_level_to_logging,
    open_message_log,
)
from qtiles.platform.qt.qobject import is_qobject_alive
from qtiles.plugin.identity import PACKAGE_NAME, PLUGIN_NAME
from qtiles.plugin.logging import logger
from qtiles.plugin.notifier.notifier_interface import NotifierInterface
from qtiles.shared.exceptions import QTilesError, QTilesWarning

iface = cast(QgisInterface, qgis_iface)


def let_us_know() -> None:
    tracker_url = plugin_metadata(PACKAGE_NAME, "tracker")
    if not tracker_url:
        report_issue()
        return

    if "github" in tracker_url:
        QDesktopServices.openUrl(QUrl(tracker_url))
    else:
        utm = utm_tags("error")
        QDesktopServices.openUrl(QUrl(f"{tracker_url}/?{utm}"))


def open_logs() -> None:
    open_message_log(iface, PLUGIN_NAME)


class MessageBarNotifier(NotifierInterface):
    """Notifier implementation for displaying messages and exceptions in QGIS.

    Provides methods to show messages and exceptions using QGIS message bar.
    """

    def __init__(
        self,
        parent: Optional[QObject],
        message_bar: Optional[QgsMessageBar] = None,
    ) -> None:
        """Initialize MessageBarNotifier with an optional parent QObject.

        :param parent: The parent QObject for this notifier.
        :param message_bar: Custom QGIS message bar. Falls back to iface.messageBar().
        """
        super().__init__(parent)
        self._message_bar = message_bar or iface.messageBar()

    def __del__(self) -> None:
        """Dismiss all messages on object deletion."""
        # A dialog's QObject children may be destroyed before this wrapper.
        message_bar = getattr(self, "_message_bar", None)
        if is_qobject_alive(message_bar):
            self.dismiss_all()

    def display_message(
        self,
        message: str,
        *,
        level: Qgis.MessageLevel = Qgis.MessageLevel.Info,
        widgets: Optional[List[QWidget]] = None,
        **kwargs,  # noqa: ANN003, ARG002
    ) -> str:
        """Display a message to the user via the QGIS message bar.

        :param message: The message to display.
        :param level: The message level as Qgis.MessageLevel.
        :param widgets: Custom widgets for message.
        :return: An identifier for the displayed message.
        """
        custom_widgets = widgets if widgets else []

        message_bar = self._message_bar
        widget = self._create_message(message)

        for custom_widget in custom_widgets:
            custom_widget.setParent(widget)
            widget.layout().addWidget(custom_widget)

        item = message_bar.pushWidget(widget, level)
        item.setObjectName("QTilesMessageBarItem")
        message_id = str(uuid.uuid4())
        item.setProperty("QTilesMessageId", message_id)

        severity = map_qgis_level_to_logging(level)
        if severity is not None:
            logger.log(
                severity,
                message,
                extra={"qgis_success": level == Qgis.MessageLevel.Success},
            )

        return message_id

    def display_exception(self, error: Exception) -> str:
        """Display an exception as an error message to the user.

        :param error: The exception to display.
        :return: An identifier for the displayed message.
        """
        if not isinstance(error, (QTilesError, QTilesWarning)):
            old_error = error
            error = (
                QTilesError()
                if not isinstance(error, Warning)
                else QTilesWarning()
            )
            error.__cause__ = old_error
            del old_error

        message = error.user_message.rstrip(".") + "."

        message_bar = self._message_bar
        widget = self._create_message(message)

        if not isinstance(error, Warning):
            self._add_error_buttons(error, widget)

        level = (
            Qgis.MessageLevel.Critical
            if not isinstance(error, QTilesWarning)
            else Qgis.MessageLevel.Warning
        )

        item = message_bar.pushWidget(widget, level)
        item.setObjectName("QTilesMessageBarItem")
        item.setProperty("QTilesMessageId", error.error_id)

        if level == Qgis.MessageLevel.Critical:
            logger.exception(error.log_message, exc_info=error)
        else:
            logger.warning(error.user_message)

        return error.error_id

    def _create_message(self, message: str) -> QgsMessageBarItem:
        # The native QTextBrowser is fixed to 1.75em, clipping wrapped text.
        # A QLabel lets the layout grow with the available width and font.
        item = self._message_bar.createMessage("", "")
        if item is None:
            raise RuntimeError("Failed to create QGIS message bar item")
        label = QLabel(f"<b>{escape(PLUGIN_NAME)}:</b> {message}", item)
        owner = self._message_bar.parentWidget()
        label.setFont(
            owner.font() if owner is not None else self._message_bar.font()
        )
        label.setWordWrap(True)
        label.setOpenExternalLinks(False)
        label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        layout = item.layout()
        if not isinstance(layout, QHBoxLayout):
            raise RuntimeError("Unexpected message bar layout")
        layout.addWidget(label, 1)
        return item

    def dismiss_message(self, message_id: str) -> None:
        """Dismiss a specific message by its identifier.

        :param message_id: The identifier of the message to dismiss.
        """
        for notification in self._message_bar.items():
            if (
                notification.objectName() != "QTilesMessageBarItem"
                or notification.property("QTilesMessageId") != message_id
            ):
                continue
            self._message_bar.popWidget(notification)

    def dismiss_all(self) -> None:
        """Dismiss all currently displayed messages."""
        for notification in self._message_bar.items():
            if notification.objectName() != "QTilesMessageBarItem":
                continue
            self._message_bar.popWidget(notification)

    def _add_error_buttons(
        self, error: QTilesError, item: QgsMessageBarItem
    ) -> None:
        def show_details() -> None:
            user_message = error.user_message.rstrip(".")
            user_message = re.sub(
                r"</?(i|b)\b[^>]*?>", "", user_message, flags=re.IGNORECASE
            )
            QMessageBox.information(
                iface.mainWindow(), user_message, error.detail or ""
            )

        if error.try_again is not None:

            def try_again() -> None:
                self._message_bar.popWidget(item)
                error.try_again()

            button = QPushButton(self.tr("Try again"))
            button.pressed.connect(try_again)
            item.layout().addWidget(button)

        for action_name, action_callback in error.actions:
            button = QPushButton(action_name)
            button.pressed.connect(action_callback)
            item.layout().addWidget(button)

        if error.detail is not None:
            button = QPushButton(self.tr("Details"))
            button.pressed.connect(show_details)
            item.layout().addWidget(button)
        else:
            button = QPushButton(self.tr("Open logs"))
            button.pressed.connect(open_logs)
            item.layout().addWidget(button)

        if type(error) is QTilesError:
            button = QPushButton(self.tr("Let us know"))
            button.pressed.connect(let_us_know)
            item.layout().addWidget(button)
