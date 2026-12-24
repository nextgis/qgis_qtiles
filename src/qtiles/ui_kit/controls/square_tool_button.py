from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtWidgets import (
    QSizePolicy,
    QToolButton,
)


class SquareToolButton(QToolButton):
    """Keep a native tool button square at the current style and DPI."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        side = max(hint.width(), hint.height())
        return QSize(side, side)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()
