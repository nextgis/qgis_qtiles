from typing import Optional

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)


class HeaderGroupBox(QWidget):
    """Place the title and optional header controls above a native frame."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._title = QLabel(self)
        self._title.setTextFormat(Qt.TextFormat.PlainText)
        font = self._title.font()
        font.setBold(True)
        self._title.setFont(font)
        self._header = QHBoxLayout()
        self._header.addWidget(self._title, 1)
        self._frame = QGroupBox(self)
        self._body = QVBoxLayout(self._frame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(self._header)
        layout.addWidget(self._frame)

    def setTitle(self, title: str) -> None:
        """Set the visible and accessible title, including from a UI form."""
        self._title.setText(title)
        self._frame.setAccessibleName(title)

    def add_header_widget(self, widget: QWidget) -> None:
        self._header.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)

    def add_content_widget(self, widget: QWidget) -> None:
        self._body.addWidget(widget)
