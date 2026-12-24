from typing import Optional, cast

from qgis.core import QgsGeometry, QgsPointXY, QgsRectangle
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool
from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QCursor, QKeyEvent

from qtiles.features.tile_grid.presentation.extent_editor import (
    create_extent_outline,
)


class ExtentDrawTool(QgsMapTool):
    """Draw an extent using the left mouse button."""

    drawingStarted = pyqtSignal()  # pyright: ignore[reportCallIssue]
    extentDrawn = pyqtSignal(QgsRectangle)  # pyright: ignore[reportCallIssue]
    extentPreviewChanged = pyqtSignal(QgsRectangle)  # pyright: ignore[reportCallIssue]
    cancelRequested = pyqtSignal()  # pyright: ignore[reportCallIssue]

    def __init__(self, canvas: QgsMapCanvas) -> None:
        super().__init__(canvas)
        self._canvas = canvas
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
        self._outline = create_extent_outline(canvas)
        self._anchor: Optional[QgsPointXY] = None
        self._cancel_pending = False
        self._draft: Optional[QgsRectangle] = None
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(30)
        self._preview_timer.timeout.connect(self._emit_preview)
        canvas.keyPressed.connect(self._on_canvas_key_pressed)
        canvas.destinationCrsChanged.connect(self._on_crs_changed)

    def flags(self) -> QgsMapTool.Flag:
        # The bindings return flags at runtime; the stubs infer an int.
        return cast(
            QgsMapTool.Flag,
            QgsMapTool.Flag.AllowZoomRect | QgsMapTool.Flag.ShowContextMenu,
        )

    def deactivate(self) -> None:
        self._reset_gesture()
        self._cancel_pending = False
        super().deactivate()

    def unload(self) -> None:
        """Release the canvas connections and outline after deactivation."""
        self._canvas.keyPressed.disconnect(self._on_canvas_key_pressed)
        self._canvas.destinationCrsChanged.disconnect(self._on_crs_changed)
        self._canvas.scene().removeItem(self._outline)
        sip.delete(self._outline)

    def canvasPressEvent(self, e: Optional[QgsMapMouseEvent]) -> None:
        if (
            e is None
            or self._cancel_pending
            or e.button() != Qt.MouseButton.LeftButton
        ):
            return
        self._anchor = e.originalMapPoint()
        self._outline.hide()
        self.drawingStarted.emit()

    def canvasMoveEvent(self, e: Optional[QgsMapMouseEvent]) -> None:
        if (
            e is None
            or self._anchor is None
            or not e.buttons() & Qt.MouseButton.LeftButton
        ):
            return
        extent = QgsRectangle(self._anchor, e.originalMapPoint())
        if extent.isEmpty() or not extent.isFinite():
            self._outline.hide()
        else:
            self._outline.setToGeometry(
                QgsGeometry.fromRect(extent),
                self._canvas.mapSettings().destinationCrs(),
            )
            self._outline.show()
        self._draft = extent
        if not self._preview_timer.isActive():
            self._preview_timer.start()

    def _emit_preview(self) -> None:
        if self._draft is not None:
            self.extentPreviewChanged.emit(self._draft)

    def canvasReleaseEvent(self, e: Optional[QgsMapMouseEvent]) -> None:
        if e is None or e.button() != Qt.MouseButton.LeftButton:
            return
        extent = (
            QgsRectangle(self._anchor, e.originalMapPoint())
            if self._anchor is not None
            else None
        )
        self._reset_gesture()
        if self._cancel_pending:
            self._cancel_pending = False
            self.cancelRequested.emit()
        elif extent is not None and extent.isFinite() and not extent.isEmpty():
            self.extentDrawn.emit(extent)
        elif extent is not None:
            self.cancelRequested.emit()

    def keyPressEvent(self, e: Optional[QKeyEvent]) -> None:
        if e is not None and e.key() == Qt.Key.Key_Escape:
            self._cancel()
            # QGIS interprets ignored tool key events as already handled.
            e.ignore()
        else:
            super().keyPressEvent(e)

    def _on_canvas_key_pressed(self, event: Optional[QKeyEvent]) -> None:
        # While a mouse button is held, QGIS emits keyPressed instead of
        # calling the active tool's keyPressEvent.
        if (
            self.isActive()
            and event is not None
            and event.key() == Qt.Key.Key_Escape
        ):
            self._cancel()

    def _on_crs_changed(self) -> None:
        if self.isActive():
            self._cancel()

    def _cancel(self) -> None:
        if self._anchor is not None:
            # Keep the tool active just long enough to consume its own release.
            self._cancel_pending = True
            self._reset_gesture()
            self.extentPreviewChanged.emit(QgsRectangle())
        elif not self._cancel_pending:
            self.cancelRequested.emit()

    def _reset_gesture(self) -> None:
        self._anchor = None
        self._draft = None
        self._preview_timer.stop()
        self._outline.hide()
