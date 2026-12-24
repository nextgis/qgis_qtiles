from typing import Optional

from qgis.PyQt.QtCore import QEvent, QSize, Qt
from qgis.PyQt.QtGui import QIcon, QPaintEvent, QPalette
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QStyle,
    QStyleOptionComboBox,
    QStylePainter,
    QWidget,
)


class ElidingComboBox(QComboBox):
    """Elide the closed label and limit the preferred width to a reference item."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._reference_text = ""
        self._reference_icon = QIcon()
        self._compact_width = 0
        self.view().setTextElideMode(Qt.TextElideMode.ElideRight)

    def set_width_reference(self, text: str, icon: QIcon) -> None:
        self._reference_text = text
        self._reference_icon = icon
        self._update_width()

    def _text_width(self, option: QStyleOptionComboBox) -> int:
        area = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            option,
            QStyle.SubControl.SC_ComboBoxEditField,
            self,
        )
        icon_width = (
            0 if option.currentIcon.isNull() else option.iconSize.width() + 4
        )
        return max(0, area.width() - icon_width - 2)

    def _update_width(self) -> None:
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        option.currentIcon = self._reference_icon
        metrics = option.fontMetrics

        def width_for(text: str) -> int:
            option.currentText = text
            text_width = metrics.horizontalAdvance(text)
            icon_width = (
                0
                if option.currentIcon.isNull()
                else option.iconSize.width() + 4
            )
            width = (
                self.style()
                .sizeFromContents(
                    QStyle.ContentsType.CT_ComboBox,
                    option,
                    QSize(text_width + icon_width + 2, metrics.height()),
                    self,
                )
                .width()
            )
            option.rect.setWidth(width)
            return width + max(0, text_width - self._text_width(option))

        self._compact_width = width_for("…")
        self.setMaximumWidth(width_for(self._reference_text))
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        if self._reference_text:
            size.setWidth(self.maximumWidth())
        return size

    def minimumSizeHint(self) -> QSize:
        size = super().minimumSizeHint()
        if self._reference_text:
            size.setWidth(self._compact_width)
        return size

    def changeEvent(self, event: Optional[QEvent]) -> None:
        super().changeEvent(event)
        if (
            getattr(self, "_reference_text", "")
            and event is not None
            and event.type()
            in (
                QEvent.Type.StyleChange,
                QEvent.Type.FontChange,
            )
        ):
            self._update_width()

    def paintEvent(self, event: Optional[QPaintEvent]) -> None:
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        painter = QStylePainter(self)
        painter.setPen(option.palette.color(QPalette.ColorRole.Text))
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        if self.currentIndex() < 0 and self.placeholderText():
            option.palette.setBrush(
                QPalette.ColorRole.ButtonText,
                option.palette.placeholderText(),
            )
            option.currentText = self.placeholderText()
        option.currentText = option.fontMetrics.elidedText(
            option.currentText,
            Qt.TextElideMode.ElideRight,
            self._text_width(option),
        )
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)
