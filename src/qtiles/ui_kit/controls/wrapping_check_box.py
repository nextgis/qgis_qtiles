from qgis.PyQt.QtCore import QEvent, QRect, QSize, Qt
from qgis.PyQt.QtGui import QPalette
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
)


class WrappingCheckBox(QCheckBox):
    """Keep native checkbox interaction while wrapping long option labels."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        policy = QSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _text_rect(self, width: int) -> QRect:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.rect = QRect(
            0, 0, width, max(self.height(), self.fontMetrics().height())
        )
        return self.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxContents, option, self
        )

    def heightForWidth(self, width: int) -> int:
        text = self._text_rect(width)
        bounds = self.fontMetrics().boundingRect(
            QRect(0, 0, max(1, text.width()), 10000),
            Qt.TextFlag.TextWordWrap,
            self.text(),
        )
        indicator = self.style().pixelMetric(
            QStyle.PixelMetric.PM_IndicatorHeight, None, self
        )
        return max(indicator, bounds.height() + 4)

    def sizeHint(self) -> QSize:
        width = min(280, super().sizeHint().width())
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.fontMetrics().height() + 4)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.setMinimumHeight(self.heightForWidth(self.width()))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event is not None and event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.StyleChange,
        ):
            self.setMinimumHeight(self.heightForWidth(self.width()))

    def paintEvent(self, event) -> None:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_CheckBox, option)
        self.style().drawItemText(
            painter,
            self._text_rect(self.width()),
            Qt.AlignmentFlag.AlignVCenter
            | Qt.AlignmentFlag.AlignLeading
            | Qt.TextFlag.TextWordWrap
            | Qt.TextFlag.TextShowMnemonic,
            option.palette,
            self.isEnabled(),
            self.text(),
            QPalette.ColorRole.WindowText,
        )

    def hitButton(self, position) -> bool:
        return self.rect().contains(position)
