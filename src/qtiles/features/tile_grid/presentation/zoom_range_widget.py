from typing import Optional, Tuple

from qgis.gui import QgsRangeSlider
from qgis.PyQt.QtCore import (
    QEvent,
    QLocale,
    QObject,
    QPoint,
    QRect,
    QSignalBlocker,
    QSize,
    Qt,
    pyqtSignal,
)
from qgis.PyQt.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QHelpEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPolygon,
    QRegion,
)
from qgis.PyQt.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStyle,
    QStyleOptionFocusRect,
    QStyleOptionFrame,
    QStyleOptionSlider,
    QStylePainter,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from qtiles.features.tile_grid.domain.inventory import (
    MAX_SELECTABLE_ZOOM,
    WORLD_WIDTH,
)
from qtiles.ui_kit.controls import IconWidget
from qtiles.ui_kit.icons.material import MaterialSymbol, material_icon

MAP_ZOOM_GUIDE_HEIGHT = 8


def _map_zoom_guide_pen(palette: QPalette) -> QPen:
    foreground = palette.color(QPalette.ColorRole.WindowText)
    background = palette.color(QPalette.ColorRole.Window)
    color = QColor.fromRgbF(
        0.8 * foreground.redF() + 0.2 * background.redF(),
        0.8 * foreground.greenF() + 0.2 * background.greenF(),
        0.8 * foreground.blueF() + 0.2 * background.blueF(),
    )
    pen = QPen(color, 1, Qt.PenStyle.DashLine)
    pen.setCosmetic(True)
    return pen


def _handle_rect(slider: QWidget, option: QStyleOptionSlider) -> QRect:
    return slider.style().subControlRect(
        QStyle.ComplexControl.CC_Slider,
        option,
        QStyle.SubControl.SC_SliderHandle,
        slider,
    )


def _range_handle_rect(slider: QgsRangeSlider, value: int) -> QRect:
    option = QStyleOptionSlider()
    option.initFrom(slider)
    option.orientation = slider.orientation()
    if option.orientation == Qt.Orientation.Horizontal:
        option.state |= QStyle.StateFlag.State_Horizontal
    option.minimum = slider.minimum()
    option.maximum = slider.maximum()
    option.tickPosition = slider.tickPosition()
    position = (
        option.minimum + option.maximum - value
        if slider.flippedDirection()
        else value
    )
    option.sliderPosition = position
    option.sliderValue = position
    return _handle_rect(slider, option)


class _ZoomToolTip(QWidget):
    """Style an in-dialog overlay as a tooltip without creating a popup."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        self.setBackgroundRole(QPalette.ColorRole.ToolTipBase)
        self._heading_label = QLabel(self)
        self._value_label = QLabel(self)
        for label in (self._heading_label, self._value_label):
            label.setForegroundRole(QPalette.ColorRole.ToolTipText)
            label.setTextFormat(Qt.TextFormat.PlainText)
        self._value_label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._content = QVBoxLayout(self)
        self._content.setSpacing(2)
        self._content.addWidget(self._heading_label)
        self._content.addWidget(self._value_label)

    def show_above(
        self, widget: QWidget, anchor: QRect, text: str, heading: str = ""
    ) -> None:
        # A native tooltip window cannot reliably follow a drag (notably on
        # Wayland). Keep the label above the dialog's children instead.
        window = widget.window()
        if self.parentWidget() is not window:
            self.setParent(window)
        if not self.isVisible():
            QToolTip.hideText()
            self.setPalette(QToolTip.palette())
            self.setFont(QToolTip.font())
            margin = 1 + self.style().pixelMetric(
                QStyle.PixelMetric.PM_ToolTipLabelFrameWidth, None, self
            )
            self._content.setContentsMargins(margin, margin, margin, margin)
        if self._heading_label.text() != heading:
            self._heading_label.setText(heading)
        self._heading_label.setVisible(bool(heading))
        if self._value_label.text() != text:
            self._value_label.setText(text)
        self.resize(self.sizeHint())
        top_center = widget.mapTo(
            window, QPoint(anchor.center().x(), anchor.top())
        )
        x = max(
            0,
            min(
                top_center.x() - self.width() // 2,
                window.width() - self.width(),
            ),
        )
        y = top_center.y() - self.height() - 4
        if y < 0:
            y = min(
                top_center.y() + anchor.height() + 4,
                window.height() - self.height(),
            )
        self.move(x, max(0, y))
        self.raise_()
        if not self.isVisible():
            self.show()

    def paintEvent(self, event: Optional[QPaintEvent]) -> None:
        painter = QStylePainter(self)
        option = QStyleOptionFrame()
        option.initFrom(self)
        painter.drawPrimitive(QStyle.PrimitiveElement.PE_PanelTipLabel, option)


class _MapZoomSlider(QSlider):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setMouseTracking(True)
        self.sliderPressed.connect(self.update_handle_cursor)
        self.sliderReleased.connect(self.update_handle_cursor)
        self.valueChanged.connect(lambda _: self.update_handle_cursor())

    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        size.setHeight(size.height() + MAP_ZOOM_GUIDE_HEIGHT)
        return size

    def handle_rect(self, value: Optional[int] = None) -> QRect:
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        if value is not None:
            option.sliderPosition = value
            option.sliderValue = value
        return _handle_rect(self, option)

    def update_handle_cursor(self, position: Optional[QPoint] = None) -> None:
        if position is None:
            position = self.mapFromGlobal(QCursor.pos())
        if (
            self.isEnabled()
            and self.isVisible()
            and (self.isSliderDown() or self.handle_rect().contains(position))
        ):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()

    def event(self, event: Optional[QEvent]) -> bool:
        handled = super().event(event)
        if event is not None:
            event_type = event.type()
            if event_type == QEvent.Type.MouseMove and isinstance(
                event, QMouseEvent
            ):
                self.update_handle_cursor(event.pos())
            elif event_type in (QEvent.Type.Enter, QEvent.Type.EnabledChange):
                self.update_handle_cursor()
            elif event_type in (
                QEvent.Type.Hide,
                QEvent.Type.WindowDeactivate,
            ) or (event_type == QEvent.Type.Leave and not self.isSliderDown()):
                self.unsetCursor()
        return handled

    def paintEvent(self, event: Optional[QPaintEvent]) -> None:
        if not self.isEnabled():
            return
        handle = self.handle_rect()
        x = handle.center().x()
        tip_y = self.height() - MAP_ZOOM_GUIDE_HEIGHT - 1
        half_width = max(3, self.fontMetrics().height() // 4)
        base_y = max(0, tip_y - half_width - 1)
        painter = QStylePainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.palette().color(QPalette.ColorRole.WindowText))
        painter.drawPolygon(
            QPolygon(
                [
                    QPoint(x - half_width, base_y),
                    QPoint(x + half_width, base_y),
                    QPoint(x, tip_y),
                ]
            )
        )
        # The guide remains visible here even when clipped by a range handle.
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(_map_zoom_guide_pen(self.palette()))
        painter.drawLine(x, tip_y + 2, x, self.height() - 1)
        if self.hasFocus():
            option = QStyleOptionFocusRect()
            option.initFrom(self)
            option.rect = handle
            painter.drawPrimitive(
                QStyle.PrimitiveElement.PE_FrameFocusRect, option
            )


class _ExportZoomSlider(QgsRangeSlider):
    """Draw the map zoom guide over the native export range slider."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self._map_zoom: Optional[int] = None

    def set_map_zoom(self, zoom: Optional[int]) -> None:
        if zoom != self._map_zoom:
            self._map_zoom = zoom
            self.update()

    def paintEvent(self, event: Optional[QPaintEvent]) -> None:
        super().paintEvent(event)
        if self._map_zoom is None or not self.isEnabled():
            return
        x = _range_handle_rect(self, self._map_zoom).center().x()
        painter = QPainter(self)
        handles = QRegion(
            _range_handle_rect(self, self.lowerValue())
        ) | QRegion(_range_handle_rect(self, self.upperValue()))
        painter.setClipRegion(QRegion(self.rect()) - handles)
        palette = self.palette()
        pen = _map_zoom_guide_pen(palette)
        # The groove can be lighter or darker than the surrounding widget.
        # A subtle contrasting edge preserves the dashes over either surface.
        edge = palette.color(QPalette.ColorRole.Window)
        edge.setAlphaF(0.6)
        edge_pen = QPen(pen)
        edge_pen.setColor(edge)
        painter.setPen(edge_pen)
        painter.drawLine(x + 1, 0, x + 1, self.height() - 1)
        painter.setPen(pen)
        painter.drawLine(x, 0, x, self.height() - 1)


class _ZoomScale(QWidget):
    def __init__(self, slider: QgsRangeSlider, parent: QWidget) -> None:
        super().__init__(parent)
        self._slider = slider
        self._supported_limits: Optional[Tuple[int, int]] = None
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )

    def set_supported_limits(self, limits: Optional[Tuple[int, int]]) -> None:
        if limits != self._supported_limits:
            self._supported_limits = limits
            self.update()

    def sizeHint(self) -> QSize:
        height = QFontMetrics(self._scale_font()).height()
        return QSize(180, height + 6)

    def _scale_font(self) -> QFont:
        font = QFont(self.font())
        if font.pointSizeF() > 0:
            font.setPointSizeF(max(6, font.pointSizeF() * 0.8))
        else:
            font.setPixelSize(max(8, round(font.pixelSize() * 0.8)))
        return font

    def value_x(self, value: int) -> int:
        handle = _range_handle_rect(self._slider, value)
        return self.mapFromGlobal(
            self._slider.mapToGlobal(handle.center())
        ).x()

    def nearest_tick(self, x: int) -> int:
        return min(
            range(self._slider.minimum(), self._slider.maximum() + 1),
            key=lambda value: abs(self.value_x(value) - x),
        )

    def unsupported_reason(self, value: int) -> str:
        limits = self._supported_limits
        if limits is None or limits[0] <= value <= limits[1]:
            return ""
        if limits[0] > limits[1]:
            return self.tr("Visible XYZ layers have no common zoom range.")
        return self.tr(
            "Outside the common zoom range of visible XYZ layers (Z{first}–Z{last})."
        ).format(first=limits[0], last=limits[1])

    def paintEvent(self, event: Optional[QPaintEvent]) -> None:
        painter = QStylePainter(self)
        group = (
            QPalette.ColorGroup.Active
            if self.isEnabled()
            else QPalette.ColorGroup.Disabled
        )
        normal = self.palette().color(group, QPalette.ColorRole.WindowText)
        muted = self.palette().color(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText
        )
        first, last = self._slider.minimum(), self._slider.maximum()
        supported_minimum, supported_maximum = self._supported_limits or (
            first,
            last,
        )
        painter.setFont(self._scale_font())
        metrics = painter.fontMetrics()
        for value in range(first, last + 1):
            supported = supported_minimum <= value <= supported_maximum
            painter.setPen(normal if supported else muted)
            x = self.value_x(value)
            major = value % 5 == 0 or value in (first, last)
            painter.drawLine(QPoint(x, 0), QPoint(x, 5 if major else 2))
            if major:
                text = str(value)
                width = metrics.horizontalAdvance(text) + 2
                left = max(0, min(self.width() - width, x - width // 2))
                painter.drawText(
                    QRect(left, 6, width, metrics.height()),
                    Qt.AlignmentFlag.AlignCenter,
                    text,
                )


class ZoomRangeWidget(QWidget):
    """Select export zoom endpoints and request canvas zoom independently.

    Map zoom is supplied by the dialog; this widget never probes map providers.
    """

    fromMapRequested = pyqtSignal(bool)  # pyright: ignore[reportCallIssue]
    mapZoomRequested = pyqtSignal(int)  # pyright: ignore[reportCallIssue]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.slider = _ExportZoomSlider(self)
        self.slider.setRangeLimits(0, MAX_SELECTABLE_ZOOM)
        self.slider.setTickPosition(QSlider.TickPosition.NoTicks)
        self.slider.setAccessibleName(self.tr("Zoom range"))
        self.map_zoom_slider = _MapZoomSlider(self)
        self.map_zoom_slider.setRange(
            self.slider.minimum(), self.slider.maximum()
        )
        self.map_zoom_slider.setTracking(True)
        self.map_zoom_slider.setPageStep(1)
        self.map_zoom_slider.setAccessibleName(self.tr("Current map zoom"))
        self.lower_spin = QSpinBox(self)
        self.upper_spin = QSpinBox(self)
        self.lower_button = self._map_button(True)
        self.upper_button = self._map_button(False)
        self._header = QGridLayout()
        self._header.setHorizontalSpacing(max(12, self.fontMetrics().height()))
        self._lower_group = self._endpoint(
            self.tr("From"), self.lower_spin, self.lower_button
        )
        self._upper_group = self._endpoint(
            self.tr("To"), self.upper_spin, self.upper_button
        )
        self._header.addWidget(
            self._lower_group, 0, 0, Qt.AlignmentFlag.AlignLeft
        )
        self._header.addWidget(
            self._upper_group, 0, 1, Qt.AlignmentFlag.AlignRight
        )
        self._stacked = False
        self._scale = _ZoomScale(self.slider, self)
        self._scale.setMouseTracking(True)
        track = QVBoxLayout()
        track.setSpacing(0)
        track.addWidget(self.map_zoom_slider)
        track.addWidget(self.slider)
        track.addWidget(self._scale)
        row = QHBoxLayout()
        self._world_icon = IconWidget(self)
        self._world_icon.setIcon(material_icon(MaterialSymbol.GLOBE_ASIA))
        self._world_icon.setToolTip(self.tr("Overview scale"))
        self._world_icon.setAccessibleName(self.tr("Overview scale"))
        row.addWidget(self._world_icon)
        row.addLayout(track, 1)
        self._local_icon = IconWidget(self)
        self._local_icon.setIcon(material_icon(MaterialSymbol.HOME_WORK))
        self._local_icon.setToolTip(self.tr("Detailed scale"))
        self._local_icon.setAccessibleName(self.tr("Detailed scale"))
        row.addWidget(self._local_icon)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addLayout(self._header)
        self._zoom_tooltip = _ZoomToolTip(self)
        self.destroyed.connect(self._zoom_tooltip.deleteLater)
        self._tooltip_source: Optional[QWidget] = None
        self._tooltip_lower_handle = True
        self._tooltip_tick = 0
        self._dragging_handle = False
        self._dragging_from_track = False
        self._range_drag_start: Optional[Tuple[int, int, int]] = None
        self._overlapping_drag_start: Optional[Tuple[int, int]] = None
        for control in (
            self.lower_spin,
            self.upper_spin,
            self.slider,
            self.map_zoom_slider,
            self._scale,
        ):
            control.installEventFilter(self)
        compass = material_icon(MaterialSymbol.EXPLORE)
        self.lower_button.setIcon(compass)
        self.upper_button.setIcon(compass)
        self._update_icon_sizes()
        self.lower_spin.valueChanged.connect(self.slider.setLowerValue)
        self.upper_spin.valueChanged.connect(self.slider.setUpperValue)
        self.slider.rangeChanged.connect(self._sync_endpoints)
        self.map_zoom_slider.valueChanged.connect(self.mapZoomRequested.emit)
        self.map_zoom_slider.valueChanged.connect(self.slider.set_map_zoom)
        self.map_zoom_slider.valueChanged.connect(self._refresh_zoom_tooltip)
        self._sync_slider_direction()
        self.setFocusProxy(self.slider)
        self.slider.setRange(0, MAX_SELECTABLE_ZOOM)
        self._sync_endpoints()
        self.set_current_zoom(None)

    def _map_button(self, lower: bool) -> QPushButton:
        button = QPushButton(self.tr("From map"), self)
        button.setAutoDefault(False)
        button.setToolTip(self.tr("Use the current map level."))
        button.clicked.connect(lambda: self.fromMapRequested.emit(lower))
        return button

    def _endpoint(
        self, text: str, spin: QSpinBox, button: QPushButton
    ) -> QWidget:
        group = QWidget(self)
        layout = QHBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel(text, group)
        label.setBuddy(spin)
        spin.setRange(self.slider.minimum(), self.slider.maximum())
        spin.setKeyboardTracking(False)
        spin.setAccessibleName(text)
        layout.addWidget(label)
        layout.addWidget(spin)
        layout.addWidget(button)
        return group

    def _update_icon_sizes(self) -> None:
        small = self.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize)
        large = self.style().pixelMetric(QStyle.PixelMetric.PM_LargeIconSize)
        size = round((small + large) / 2)
        for widget in (self._world_icon, self._local_icon):
            widget.setIconSize(QSize(size, size))
        for button in (self.lower_button, self.upper_button):
            button.setIconSize(QSize(small, small))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event is not None and event.type() == QEvent.Type.StyleChange:
            if hasattr(self, "_local_icon"):
                self._update_icon_sizes()
        if (
            event is not None
            and event.type() == QEvent.Type.LayoutDirectionChange
        ):
            self._sync_slider_direction()

    def _sync_slider_direction(self) -> None:
        self.map_zoom_slider.setInvertedAppearance(
            self.slider.flippedDirection()
        )

    def _sync_endpoints(self) -> None:
        for spin, value in (
            (self.lower_spin, self.slider.lowerValue()),
            (self.upper_spin, self.slider.upperValue()),
        ):
            with QSignalBlocker(spin):
                spin.setValue(value)
            spin.setToolTip(self._scale_tooltip(value))
        self._refresh_zoom_tooltip()

    def _scale_tooltip(self, zoom: int) -> str:
        scale = round(WORLD_WIDTH / (256 * (1 << zoom)) * 96 / 0.0254)
        return f"Z{zoom} ≈ 1:{QLocale().toString(scale)}"

    def set_supported_limits(self, limits: Optional[Tuple[int, int]]) -> None:
        """Dim levels outside the shared XYZ range without restricting selection."""
        self._scale.set_supported_limits(limits)

    def set_current_zoom(self, zoom: Optional[int]) -> None:
        """Synchronize canvas navigation without requesting another zoom."""
        available = zoom is not None
        self.map_zoom_slider.setEnabled(available)
        self.map_zoom_slider.setToolTip(
            "" if available else self.tr("Map level is unavailable.")
        )
        self.lower_button.setEnabled(available)
        self.upper_button.setEnabled(available)
        if self.map_zoom_slider.isSliderDown():
            if not available:
                self.slider.set_map_zoom(None)
            return
        with QSignalBlocker(self.map_zoom_slider):
            self.map_zoom_slider.setValue(zoom if zoom is not None else 0)
        self.slider.set_map_zoom(
            self.map_zoom_slider.value() if available else None
        )
        self.map_zoom_slider.update_handle_cursor()
        self._refresh_zoom_tooltip()

    def _handle_hits(
        self, source: QWidget, point: QPoint
    ) -> Tuple[bool, bool]:
        if source is self.map_zoom_slider:
            return self.map_zoom_slider.handle_rect().contains(point), False
        return (
            _range_handle_rect(self.slider, self.slider.lowerValue()).contains(
                point
            ),
            _range_handle_rect(self.slider, self.slider.upperValue()).contains(
                point
            ),
        )

    def _hide_zoom_tooltip(self) -> None:
        if (
            self._dragging_from_track
            and self._tooltip_source is self.map_zoom_slider
        ):
            # End the track drag without sending a release signal on hide.
            with QSignalBlocker(self.map_zoom_slider):
                self.map_zoom_slider.setSliderDown(False)
            self.map_zoom_slider.update_handle_cursor()
        self._tooltip_source = None
        self._dragging_handle = False
        self._dragging_from_track = False
        self._range_drag_start = None
        self._overlapping_drag_start = None
        self._zoom_tooltip.hide()

    def _track_zoom(self, source: QWidget, x: int) -> int:
        # Measure from the styled handle centers, including inverted directions.
        if source is self.slider:
            minimum, maximum = self.slider.minimum(), self.slider.maximum()
            first = _range_handle_rect(self.slider, minimum)
            last = _range_handle_rect(self.slider, maximum)
        else:
            minimum, maximum = (
                self.map_zoom_slider.minimum(),
                self.map_zoom_slider.maximum(),
            )
            first = self.map_zoom_slider.handle_rect(minimum)
            last = self.map_zoom_slider.handle_rect(maximum)
        start_x, end_x = first.center().x(), last.center().x()
        return QStyle.sliderValueFromPosition(
            minimum,
            maximum,
            x - min(start_x, end_x),
            abs(end_x - start_x),
            start_x > end_x,
        )

    def _move_track_handle(self, source: QWidget, x: int) -> None:
        value = self._track_zoom(source, x)
        if source is self.map_zoom_slider:
            self.map_zoom_slider.setSliderPosition(value)
        elif self._range_drag_start is not None:
            initial, lower, upper = self._range_drag_start
            delta = max(
                self.slider.minimum() - lower,
                min(value - initial, self.slider.maximum() - upper),
            )
            self.slider.setRange(lower + delta, upper + delta)
        elif self._tooltip_lower_handle:
            self.slider.setLowerValue(min(value, self.slider.upperValue()))
        else:
            self.slider.setUpperValue(max(value, self.slider.lowerValue()))
        self._refresh_zoom_tooltip()

    def _start_track_drag(self, source: QWidget, x: int) -> None:
        if source is self.slider:
            lower, upper = self.slider.lowerValue(), self.slider.upperValue()
            lower_x = _range_handle_rect(self.slider, lower).center().x()
            upper_x = _range_handle_rect(self.slider, upper).center().x()
            if min(lower_x, upper_x) < x < max(lower_x, upper_x):
                # Native range drag hit areas and RTL behavior vary by style.
                self._range_drag_start = (
                    self._track_zoom(source, x),
                    lower,
                    upper,
                )
            else:
                self._tooltip_lower_handle = (
                    abs(x - lower_x) <= abs(x - upper_x)
                    if lower_x != upper_x
                    else self._track_zoom(source, x) < lower
                )
        else:
            self.map_zoom_slider.setSliderDown(True)
        self._tooltip_source = source
        self._dragging_handle = True
        self._dragging_from_track = True
        self._overlapping_drag_start = None
        self._move_track_handle(source, x)

    def _refresh_zoom_tooltip(self) -> None:
        source = self._tooltip_source
        if source is None:
            return
        if not source.isEnabled() or not source.isVisible():
            self._hide_zoom_tooltip()
            return

        heading = ""
        if source is self.slider:
            lower = self.slider.lowerValue()
            upper = self.slider.upperValue()
            if self._range_drag_start is not None:
                anchor = _range_handle_rect(self.slider, lower).united(
                    _range_handle_rect(self.slider, upper)
                )
                text = f"{self._scale_tooltip(lower)}\n{self._scale_tooltip(upper)}"
            else:
                # QGIS chooses the moving endpoint from the drag direction.
                if self._overlapping_drag_start is not None:
                    start_lower, start_upper = self._overlapping_drag_start
                    if lower != start_lower or upper != start_upper:
                        self._tooltip_lower_handle = lower != start_lower
                value = lower if self._tooltip_lower_handle else upper
                anchor = _range_handle_rect(self.slider, value)
                text = self._scale_tooltip(value)
        elif source is self.map_zoom_slider:
            value = self.map_zoom_slider.sliderPosition()
            anchor = self.map_zoom_slider.handle_rect()
            heading = self.tr("Current map zoom")
            text = self._scale_tooltip(value)
        elif source is self._scale:
            value = self._tooltip_tick
            anchor = QRect(
                self._scale.value_x(value), 0, 1, self._scale.height()
            )
            text = self._scale_tooltip(value)
            reason = self._scale.unsupported_reason(value)
            if reason:
                text += "\n" + reason
        else:
            anchor = source.rect()
            text = source.toolTip()
        self._zoom_tooltip.show_above(source, anchor, text, heading)

    def eventFilter(
        self, watched: Optional[QObject], event: Optional[QEvent]
    ) -> bool:
        if not isinstance(watched, QWidget) or event is None:
            return False
        is_slider = watched is self.slider or watched is self.map_zoom_slider
        event_type = event.type()
        if watched is self._scale and watched.isEnabled():
            if (
                isinstance(event, QHelpEvent)
                and event_type == QEvent.Type.ToolTip
            ):
                self._tooltip_source = watched
                self._tooltip_tick = self._scale.nearest_tick(event.pos().x())
                self._refresh_zoom_tooltip()
                return True
            if (
                isinstance(event, QMouseEvent)
                and event_type == QEvent.Type.MouseMove
                and watched is self._tooltip_source
            ):
                self._tooltip_tick = self._scale.nearest_tick(event.pos().x())
                self._refresh_zoom_tooltip()
        if (
            isinstance(event, QHelpEvent)
            and event_type == QEvent.Type.ToolTip
            and watched.isEnabled()
        ):
            if is_slider:
                if self._dragging_handle:
                    return True
                lower, upper = self._handle_hits(watched, event.pos())
                if not (lower or upper):
                    return False
                self._tooltip_lower_handle = lower
            self._tooltip_source = watched
            self._refresh_zoom_tooltip()
            return True

        if (
            is_slider
            and watched.isEnabled()
            and isinstance(event, QMouseEvent)
        ):
            # Keep the endpoint picked on press even if the pointer crosses the other handle.
            if self._dragging_from_track and watched is self._tooltip_source:
                if event_type == QEvent.Type.MouseMove:
                    if event.buttons() & Qt.MouseButton.LeftButton:
                        self._move_track_handle(watched, event.pos().x())
                    return True
                if (
                    event_type == QEvent.Type.MouseButtonRelease
                    and event.button() == Qt.MouseButton.LeftButton
                ):
                    self._move_track_handle(watched, event.pos().x())
                    self._dragging_from_track = False
                    self._dragging_handle = False
                    self._range_drag_start = None
                    if watched is self.map_zoom_slider:
                        self.map_zoom_slider.setSliderDown(False)
                    lower, upper = self._handle_hits(watched, event.pos())
                    if lower or upper:
                        self._tooltip_lower_handle = lower
                        self._refresh_zoom_tooltip()
                    else:
                        self._hide_zoom_tooltip()
                    return True
            if (
                event_type
                in (
                    QEvent.Type.MouseButtonPress,
                    QEvent.Type.MouseButtonDblClick,
                )
                and event.button() == Qt.MouseButton.LeftButton
                and event.buttons() == Qt.MouseButton.LeftButton
            ):
                lower, upper = self._handle_hits(watched, event.pos())
                if lower or upper:
                    self._dragging_handle = True
                    self._tooltip_lower_handle = lower
                    self._tooltip_source = watched
                    if lower and upper:
                        self._overlapping_drag_start = (
                            self.slider.lowerValue(),
                            self.slider.upperValue(),
                        )
                    self._refresh_zoom_tooltip()
                else:
                    self._start_track_drag(watched, event.pos().x())
                    return True
            elif watched is self._tooltip_source and event_type in (
                QEvent.Type.MouseMove,
                QEvent.Type.MouseButtonRelease,
            ):
                if (
                    event_type == QEvent.Type.MouseButtonRelease
                    and event.button() == Qt.MouseButton.LeftButton
                ):
                    self._dragging_handle = False
                    self._overlapping_drag_start = None
                if not self._dragging_handle:
                    lower, upper = self._handle_hits(watched, event.pos())
                    if lower or upper:
                        self._tooltip_lower_handle = lower
                        self._refresh_zoom_tooltip()
                    else:
                        self._hide_zoom_tooltip()

        if watched is self._tooltip_source:
            if event_type in (
                QEvent.Type.Hide,
                QEvent.Type.WindowDeactivate,
                QEvent.Type.EnabledChange,
                QEvent.Type.UngrabMouse,
            ) or (
                event_type == QEvent.Type.Leave and not self._dragging_handle
            ):
                self._hide_zoom_tooltip()
            elif event_type in (QEvent.Type.Move, QEvent.Type.Resize):
                self._refresh_zoom_tooltip()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:
        required = (
            self._lower_group.sizeHint().width()
            + self._upper_group.sizeHint().width()
            + max(
                self._header.horizontalSpacing(), self.fontMetrics().height()
            )
        )
        stacked = self.width() < required
        if stacked != self._stacked:
            self._header.removeWidget(self._upper_group)
            self._header.addWidget(
                self._upper_group,
                1 if stacked else 0,
                0 if stacked else 1,
                Qt.AlignmentFlag.AlignRight,
            )
            self._stacked = stacked
        super().resizeEvent(event)
