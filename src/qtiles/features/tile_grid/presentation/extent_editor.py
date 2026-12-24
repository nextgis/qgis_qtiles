import math
from typing import Callable, List, Optional, Tuple

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
)
from qgis.gui import (
    QgsMapCanvas,
    QgsMapToolPan,
    QgsRubberBand,
    QgsVertexMarker,
)
from qgis.PyQt import sip
from qgis.PyQt.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QRectF,
    Qt,
    QTimer,
    pyqtSignal,
)
from qgis.PyQt.QtGui import QColor, QKeyEvent, QMouseEvent, QTransform

from qtiles.features.tile_grid.domain.extent import (
    latitude_from_mercator_y,
    mercator_y_from_latitude,
    translate_extent,
)
from qtiles.features.tile_grid.domain.inventory import (
    SnappedEdges,
    retain_snapped_edges,
)
from qtiles.features.tile_grid.infrastructure.extent import (
    compute_target_extent,
)
from qtiles.features.tile_grid.infrastructure.polygon import (
    polygon_rings,
    project_polygon,
    same_polygon,
)
from qtiles.features.tile_grid.presentation.snapping import (
    ExtentSnapTargets,
    SnapMatch,
    rectangle_bounds,
)
from qtiles.features.tile_grid.presentation.tile_grid_renderer import (
    PREVIEW_COLOR,
    WEB_MERCATOR_WORLD_WIDTH,
)


def create_extent_outline(canvas: QgsMapCanvas) -> QgsRubberBand:
    """Create the shared outline for drawing and editing an extent."""
    outline = QgsRubberBand(canvas, Qgis.GeometryType.Polygon)
    outline.setStrokeColor(QColor(PREVIEW_COLOR))
    outline.setFillColor(QColor(255, 140, 0, 20))
    outline.setWidth(1)
    outline.setZValue(1000)
    outline.hide()
    return outline


class ExtentEditor(QObject):
    """Edit rectangle or polygon coverage without replacing the canvas map tool.

    The outline and handles are canvas items, not map layers. Only left-button
    handle drags with the Pan tool are intercepted. Preview drafts are
    coalesced; the selected extent is committed on release and restored on
    cancellation.
    The owner must call :meth:`unload` when closing the configuration dialog.

    :param canvas: Canvas on which to show and resize the extent.
    :param parent: Owner of this interaction controller.
    :param snap_targets: Provider of the current viewport's tile grid.
    """

    # QGIS 4's bundled stubs incorrectly require an arguments parameter.
    extentChanged = pyqtSignal(QgsRectangle, object)  # pyright: ignore[reportCallIssue]
    extentPreviewChanged = pyqtSignal(QgsRectangle, object)  # pyright: ignore[reportCallIssue]
    editingChanged = pyqtSignal(bool)  # pyright: ignore[reportCallIssue]
    polygonChanged = pyqtSignal(QgsGeometry)  # pyright: ignore[reportCallIssue]
    polygonPreviewChanged = pyqtSignal(object)  # pyright: ignore[reportCallIssue]
    HIT_RADIUS = 9
    PREVIEW_DELAY_MS = 30

    def __init__(
        self,
        canvas: QgsMapCanvas,
        parent: QObject,
        snap_targets: Callable[[], Optional[ExtentSnapTargets]],
    ) -> None:
        super().__init__(parent)
        self._canvas = canvas
        self._crs = QgsCoordinateReferenceSystem.fromEpsgId(4326)
        self._extent: Optional[QgsRectangle] = None
        self._polygon: Optional[QgsGeometry] = None
        self._polygon_draft: Optional[QgsGeometry] = None
        self._polygon_vertex: Optional[int] = None
        self._polygon_markers: List[Tuple[int, QgsVertexMarker]] = []
        self._draft: Optional[QgsRectangle] = None
        self._snapped_edges = SnappedEdges.NONE
        self._draft_snapped_edges = SnappedEdges.NONE
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(self.PREVIEW_DELAY_MS)
        self._preview_timer.timeout.connect(self._emit_preview)
        self._anchor: Optional[QgsPointXY] = None
        self._drag_handle: Optional[int] = None
        self._drag_position: Optional[QPoint] = None
        self._drag_start_position: Optional[QPoint] = None
        self._get_snap_targets = snap_targets
        self._snap_enabled = False
        self._snap_targets: Optional[ExtentSnapTargets] = None
        self._visible = False
        self._unloaded = False
        self._cursor_changed = False
        self._drag_pressed = False
        self._previous_cursor = canvas.viewport().cursor()
        self._highlighted_handle: Optional[Tuple[int, bool]] = None
        self._markers: List[QgsVertexMarker] = []
        for index in range(9):
            marker = QgsVertexMarker(canvas)
            marker.setIconType(
                QgsVertexMarker.IconType.ICON_CROSS
                if index == 8
                else QgsVertexMarker.IconType.ICON_BOX
            )
            marker.setIconSize(13 if index == 8 else 9)
            marker.setPenWidth(2)
            marker.setColor(QColor(PREVIEW_COLOR))
            marker.setFillColor(QColor("white"))
            marker.setZValue(1001)
            marker.hide()
            self._markers.append(marker)
        self._outline = create_extent_outline(canvas)
        canvas.viewport().installEventFilter(self)
        canvas.installEventFilter(self)
        canvas.extentsChanged.connect(self._update_items)
        canvas.destinationCrsChanged.connect(self._cancel_drag)
        canvas.transformContextChanged.connect(self._cancel_drag)
        canvas.mapToolSet.connect(self._cancel_drag)

    def set_polygon(self, polygon: Optional[QgsGeometry]) -> None:
        """Display the polygon with vertex handles instead of rectangle controls."""
        if self._unloaded or same_polygon(polygon, self._polygon):
            return
        self._cancel_drag()
        self._polygon = QgsGeometry(polygon) if polygon is not None else None
        for _, marker in self._polygon_markers:
            self._canvas.scene().removeItem(marker)
            sip.delete(marker)
        self._polygon_markers.clear()
        if polygon is not None:
            index = 0
            for part in polygon_rings(polygon):
                for ring in part:
                    for _ in ring[:-1]:
                        marker = QgsVertexMarker(self._canvas)
                        marker.setIconType(QgsVertexMarker.IconType.ICON_BOX)
                        marker.setIconSize(9)
                        marker.setPenWidth(2)
                        marker.setColor(QColor(PREVIEW_COLOR))
                        marker.setFillColor(QColor("white"))
                        marker.setZValue(1001)
                        marker.hide()
                        self._polygon_markers.append((index, marker))
                        index += 1
                    index += (
                        1  # The closing point moves with the first vertex.
                    )
        self._update_items()

    def set_extent(
        self,
        extent: Optional[QgsRectangle],
        snapped_edges: SnappedEdges = SnappedEdges.NONE,
    ) -> None:
        """Synchronize the handles with the selection made in the dialog."""
        if self._unloaded:
            return
        before = (
            rectangle_bounds(self._extent)
            if self._extent is not None
            else None
        )
        after = rectangle_bounds(extent) if extent is not None else None
        if before == after and snapped_edges == self._snapped_edges:
            return
        self._cancel_drag()
        self._extent = QgsRectangle(extent) if extent is not None else None
        self._snapped_edges = snapped_edges
        self._update_items()

    def set_visible(self, visible: bool) -> None:
        """Enable editing only while the preview and configuration allow it."""
        if self._unloaded or visible == self._visible:
            return
        self._visible = visible
        self._cancel_drag()

    def set_snapping_enabled(self, enabled: bool) -> None:
        """Enable proximity snapping for subsequent extent drags."""
        self._snap_enabled = enabled

    def unload(self) -> None:
        """Remove event filtering, signal connections and canvas items."""
        if self._unloaded:
            return
        self._visible = False
        self._cancel_drag()
        self._unloaded = True
        self._canvas.viewport().removeEventFilter(self)
        self._canvas.removeEventFilter(self)
        self._canvas.extentsChanged.disconnect(self._update_items)
        self._canvas.destinationCrsChanged.disconnect(self._cancel_drag)
        self._canvas.transformContextChanged.disconnect(self._cancel_drag)
        self._canvas.mapToolSet.disconnect(self._cancel_drag)
        for item in (
            [self._outline]
            + self._markers
            + [m for _, m in self._polygon_markers]
        ):
            self._canvas.scene().removeItem(item)
            sip.delete(item)

    def _transform(self) -> QgsCoordinateTransform:
        return QgsCoordinateTransform(
            self._crs,
            self._canvas.mapSettings().destinationCrs(),
            QgsProject.instance(),
        )

    def _corners(self, extent: QgsRectangle) -> List[QgsPointXY]:
        return [
            QgsPointXY(extent.xMinimum(), extent.yMinimum()),
            QgsPointXY(extent.xMaximum(), extent.yMinimum()),
            QgsPointXY(extent.xMaximum(), extent.yMaximum()),
            QgsPointXY(extent.xMinimum(), extent.yMaximum()),
        ]

    def _update_items(self) -> None:
        if not self.editing:
            self._set_hover_handle(None)
        for marker in self._markers:
            marker.hide()
        for _, marker in self._polygon_markers:
            marker.hide()
        self._outline.hide()
        if self._polygon is not None:
            if self._visible and not self._unloaded:
                self._update_polygon_items()
            return
        extent = self._draft if self._draft is not None else self._extent
        if self._unloaded or not self._visible or extent is None:
            return
        try:
            transform = self._transform()
            points = [
                transform.transform(point) for point in self._corners(extent)
            ]
            if not all(
                math.isfinite(point.x()) and math.isfinite(point.y())
                for point in points
            ):
                return
            # Edge handles sit at the visual midpoint of each projected edge,
            # not at its WGS84 midpoint (which shifts in nonlinear projections).
            points += [
                QgsPointXY(
                    (points[index].x() + points[(index + 1) % 4].x()) / 2,
                    (points[index].y() + points[(index + 1) % 4].y()) / 2,
                )
                for index in range(4)
            ]
            points.append(
                QgsPointXY(
                    sum(point.x() for point in points[:4]) / 4,
                    sum(point.y() for point in points[:4]) / 4,
                )
            )
            for index, (marker, point) in enumerate(
                zip(self._markers, points)
            ):
                marker.setCenter(point)
                if 4 <= index < 8:
                    coordinates = self._canvas.getCoordinateTransform()
                    first = coordinates.transform(points[index - 4])
                    second = coordinates.transform(points[(index - 3) % 4])
                    angle = math.degrees(
                        math.atan2(
                            second.y() - first.y(), second.x() - first.x()
                        )
                    )
                    # Keep a constant screen size, elongated along the edge.
                    marker.setTransform(
                        QTransform().rotate(angle).scale(2.0, 0.65)
                    )
                marker.show()
            self._outline.setToGeometry(
                QgsGeometry.fromRect(extent), self._crs
            )
            self._outline.show()
        except QgsCsException:
            pass

    def _hit_handle(self, position: QPoint) -> Optional[int]:
        if not self._visible or self._extent is None:
            return None
        closest = None
        distance = float("inf")
        for index, marker in enumerate(self._markers):
            if not marker.isVisible():
                continue
            screen = self._canvas.getCoordinateTransform().transform(
                marker.center()
            )
            squared = (screen.x() - position.x()) ** 2 + (
                screen.y() - position.y()
            ) ** 2
            if index < 4:
                hit = squared <= self.HIT_RADIUS**2
            else:
                local = marker.mapFromScene(self._canvas.mapToScene(position))
                hit = (
                    marker.boundingRect()
                    .adjusted(-3, -3, 3, 3)
                    .contains(local)
                )
            if hit and squared < distance:
                closest = index
                distance = squared
        return closest

    def _set_handle_highlight(
        self, handle: Optional[int], *, pressed: bool = False
    ) -> None:
        highlight = (
            (handle, pressed) if handle is not None and handle < 8 else None
        )
        if highlight == self._highlighted_handle:
            return
        if self._highlighted_handle is not None:
            marker = self._markers[self._highlighted_handle[0]]
            marker.setFillColor(QColor("white"))
        self._highlighted_handle = highlight
        if highlight is not None:
            marker = self._markers[highlight[0]]
            marker.setFillColor(
                QColor(PREVIEW_COLOR if pressed else "#ffe3c9")
            )

    def _set_hover_handle(self, handle: Optional[int]) -> None:
        self._set_handle_highlight(handle)
        if handle is None:
            self._restore_cursor()
        else:
            self._set_resize_cursor(handle)

    def _set_resize_cursor(self, handle: int) -> None:
        if not self._cursor_changed:
            self._previous_cursor = self._canvas.viewport().cursor()
            self._cursor_changed = True
        if handle == 8:
            self._canvas.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
            return
        points = self._canvas.getCoordinateTransform()
        opposite_handle = (
            (handle + 2) % 4 if handle < 4 else 4 + (handle - 4 + 2) % 4
        )
        first = points.transform(self._markers[handle].center())
        if handle < 4:
            # Bisect adjacent unit edge directions, not the rectangle diagonal:
            # aspect ratio must not turn a corner cursor into an edge cursor.
            direction_x = direction_y = 0.0
            for neighbor in ((handle + 1) % 4, (handle - 1) % 4):
                adjacent = points.transform(self._markers[neighbor].center())
                delta_x, delta_y = (
                    first.x() - adjacent.x(),
                    first.y() - adjacent.y(),
                )
                length = math.hypot(delta_x, delta_y)
                if length:
                    direction_x += delta_x / length
                    direction_y += delta_y / length
            angle = math.atan2(direction_y, direction_x)
        else:
            opposite = points.transform(
                self._markers[opposite_handle].center()
            )
            angle = math.atan2(
                first.y() - opposite.y(), first.x() - opposite.x()
            )
        direction = int(math.floor(angle / (math.pi / 4) + 0.5)) % 4
        cursors = (
            Qt.CursorShape.SizeHorCursor,
            Qt.CursorShape.SizeFDiagCursor,
            Qt.CursorShape.SizeVerCursor,
            Qt.CursorShape.SizeBDiagCursor,
        )
        self._canvas.viewport().setCursor(cursors[direction])

    def _restore_cursor(self) -> None:
        if self._cursor_changed:
            self._canvas.viewport().setCursor(self._previous_cursor)
            self._cursor_changed = False

    @property
    def editing(self) -> bool:
        return self._anchor is not None or self._polygon_vertex is not None

    def _emit_preview(self) -> None:
        if (
            self._polygon_vertex is not None
            and self._polygon_draft is not None
        ):
            self.polygonPreviewChanged.emit(QgsGeometry(self._polygon_draft))
            return
        if self.editing and self._draft is not None:
            self.extentPreviewChanged.emit(
                QgsRectangle(self._draft), self._draft_snapped_edges
            )

    def _cancel_drag(self) -> None:
        if self._polygon_vertex is not None:
            self._finish_vertex_drag(commit=False)
        else:
            self._end_drag(restore_preview=True)

    def _polygon_transform(self) -> QgsCoordinateTransform:
        return QgsCoordinateTransform(
            QgsCoordinateReferenceSystem.fromEpsgId(3857),
            self._canvas.mapSettings().destinationCrs(),
            QgsProject.instance(),
        )

    def _update_polygon_items(self) -> None:
        polygon = self._polygon_draft or self._polygon
        if polygon is None:
            raise RuntimeError("No polygon to edit")
        try:
            transform = self._polygon_transform()
            points = [
                point
                for part in polygon_rings(polygon)
                for ring in part
                for point in ring
            ]
            for index, marker in self._polygon_markers:
                point = transform.transform(points[index])
                if math.isfinite(point.x()) and math.isfinite(point.y()):
                    marker.setCenter(point)
                    marker.setFillColor(
                        QColor(
                            PREVIEW_COLOR
                            if index == self._polygon_vertex
                            else "white"
                        )
                    )
                    marker.show()
            self._outline.setToGeometry(polygon, transform.sourceCrs())
            self._outline.show()
        except QgsCsException:
            pass

    def _move_vertex(self, position: QPoint) -> None:
        if self._polygon is None or self._polygon_vertex is None:
            raise RuntimeError("No active polygon vertex")
        try:
            point = self._polygon_transform().transform(
                self._canvas.getCoordinateTransform().toMapCoordinates(
                    position.x(), position.y()
                ),
                Qgis.TransformDirection.Reverse,
            )
        except QgsCsException:
            return
        if not math.isfinite(point.x()) or not math.isfinite(point.y()):
            return
        draft = QgsGeometry(self._polygon)
        if draft.moveVertex(point.x(), point.y(), self._polygon_vertex):
            self._polygon_draft = draft
            self._update_items()
            if not self._preview_timer.isActive():
                self._preview_timer.start()

    def _finish_vertex_drag(self, *, commit: bool) -> None:
        draft = self._polygon_draft
        self._preview_timer.stop()
        self._polygon_vertex = None
        self._polygon_draft = None
        self._restore_cursor()
        self.polygonPreviewChanged.emit(None)
        if (
            commit
            and draft is not None
            and not same_polygon(draft, self._polygon)
        ):
            # Match the same precision as imports at exact XYZ boundaries.
            self.polygonChanged.emit(
                project_polygon(
                    draft, QgsCoordinateReferenceSystem.fromEpsgId(3857)
                )
            )
        self._update_items()
        self.editingChanged.emit(False)

    def _polygon_event(self, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Hide, QEvent.Type.UngrabMouse):
            self._drag_pressed = False
            self._cancel_drag()
            return False
        if self._polygon_vertex is not None and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key.Key_Escape:
                self._finish_vertex_drag(commit=False)
                return True
        if not isinstance(event, QMouseEvent):
            return False
        if self._drag_pressed:
            if (
                event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self._drag_pressed = False
                if self._polygon_vertex is not None:
                    if (
                        self._polygon_draft is not None
                        or event.pos() != self._drag_start_position
                    ):
                        self._move_vertex(event.pos())
                    self._finish_vertex_drag(commit=True)
                return True
            if (
                event.type() == QEvent.Type.MouseMove
                and event.buttons() == Qt.MouseButton.LeftButton
            ):
                if self._polygon_vertex is not None:
                    self._move_vertex(event.pos())
                return True
            return False
        if (
            self._visible
            and event.type() == QEvent.Type.MouseButtonPress
            and event.buttons() == Qt.MouseButton.LeftButton
        ):
            transform = self._canvas.getCoordinateTransform()
            position = event.pos()
            best = self.HIT_RADIUS**2
            for index, marker in self._polygon_markers:
                if marker.isVisible():
                    screen = transform.transform(marker.center())
                    distance = (screen.x() - position.x()) ** 2 + (
                        screen.y() - position.y()
                    ) ** 2
                    if distance < best:
                        best = distance
                        self._polygon_vertex = index
            if self._polygon_vertex is not None:
                self._drag_pressed = True
                self._drag_start_position = QPoint(position)
                self._previous_cursor = self._canvas.viewport().cursor()
                self._cursor_changed = True
                self._canvas.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
                self._canvas.setFocus(Qt.FocusReason.MouseFocusReason)
                self._update_items()
                self.editingChanged.emit(True)
                return True
        return False

    def _end_drag(self, restore_preview: bool) -> None:
        was_editing = self.editing
        self._preview_timer.stop()
        self._anchor = None
        self._drag_handle = None
        self._drag_position = None
        self._drag_start_position = None
        self._snap_targets = None
        self._draft = None
        self._draft_snapped_edges = SnappedEdges.NONE
        self._update_items()
        if was_editing:
            if restore_preview and self._extent is not None:
                self.extentPreviewChanged.emit(
                    QgsRectangle(self._extent), self._snapped_edges
                )
            self.editingChanged.emit(False)

    def _proportional_extent(
        self,
        point: QgsPointXY,
        symmetric: bool,
        domain: QgsRectangle,
        snap: Optional[SnapMatch] = None,
    ) -> QgsRectangle:
        if self._extent is None or self._drag_handle is None:
            raise RuntimeError("Missing extent for the current edit")
        extent = self._extent
        handle = self._drag_handle
        center = extent.center()
        horizontal_edge = handle in (5, 7)
        vertical_edge = handle in (4, 6)
        if symmetric:
            origin = center
        elif horizontal_edge:
            origin = QgsPointXY(
                extent.xMinimum() if handle == 5 else extent.xMaximum(),
                center.y(),
            )
        elif vertical_edge:
            origin = QgsPointXY(
                center.x(),
                extent.yMaximum() if handle == 4 else extent.yMinimum(),
            )
        else:
            origin = self._anchor
        if origin is None:
            raise RuntimeError("Missing drag origin")
        width = extent.width() / (2 if symmetric or vertical_edge else 1)
        height = extent.height() / (2 if symmetric or horizontal_edge else 1)
        delta_x, delta_y = point.x() - origin.x(), point.y() - origin.y()
        sign_x = 1 if delta_x >= 0 else -1
        sign_y = 1 if delta_y >= 0 else -1
        centered_x = symmetric or vertical_edge
        centered_y = symmetric or horizontal_edge
        scale_x, scale_y = abs(delta_x) / width, abs(delta_y) / height
        scale = (
            scale_x
            if horizontal_edge
            else scale_y
            if vertical_edge
            else max(scale_x, scale_y)
        )
        if snap is not None:
            scale = (
                (snap.coordinate - origin.x()) * sign_x / width
                if snap.side % 2 == 0
                else (snap.coordinate - origin.y()) * sign_y / height
            )
        available_x = (
            min(origin.x() - domain.xMinimum(), domain.xMaximum() - origin.x())
            if centered_x
            else domain.xMaximum() - origin.x()
            if sign_x > 0
            else origin.x() - domain.xMinimum()
        )
        available_y = (
            min(origin.y() - domain.yMinimum(), domain.yMaximum() - origin.y())
            if centered_y
            else domain.yMaximum() - origin.y()
            if sign_y > 0
            else origin.y() - domain.yMinimum()
        )
        limit = min(available_x / width, available_y / height)
        # Stay just inside world bounds when floating-point multiplication
        # rounds the constrained corner beyond the domain by one ULP.
        scale = max(0.0, min(scale, limit * (1 - 1e-15)))
        width *= scale
        height *= scale
        return QgsRectangle(
            origin.x() - width
            if centered_x
            else min(origin.x(), origin.x() + sign_x * width),
            origin.y() - height
            if centered_y
            else min(origin.y(), origin.y() + sign_y * height),
            origin.x() + width
            if centered_x
            else max(origin.x(), origin.x() + sign_x * width),
            origin.y() + height
            if centered_y
            else max(origin.y(), origin.y() + sign_y * height),
        )

    def _preserve_tile_height(self) -> bool:
        latitude_edges = SnappedEdges.SOUTH | SnappedEdges.NORTH
        return (
            self._snap_enabled
            and self._snap_targets is not None
            and self._snapped_edges & latitude_edges == latitude_edges
        )

    def _translated_extent(
        self, point: QgsPointXY, domain: QgsRectangle
    ) -> QgsRectangle:
        if self._extent is None or self._anchor is None:
            raise RuntimeError("Missing extent for the current edit")
        return QgsRectangle(
            *translate_extent(
                rectangle_bounds(self._extent),
                (self._anchor.x(), self._anchor.y()),
                (point.x(), point.y()),
                rectangle_bounds(domain),
                preserve_tile_height=self._preserve_tile_height(),
            )
        )

    def _resize_sides(
        self, point: QgsPointXY, symmetric: bool
    ) -> Tuple[int, ...]:
        if self._extent is None or self._drag_handle is None:
            raise RuntimeError("Missing extent for the current edit")
        handle = self._drag_handle
        origin = (
            self._extent.center()
            if symmetric
            else self._corners(self._extent)[(handle + 2) % 4]
        )
        x_side = 2 if point.x() >= origin.x() else 0
        y_side = 3 if point.y() >= origin.y() else 1
        if handle in (4, 6):
            return (y_side,)
        if handle in (5, 7):
            return (x_side,)
        return x_side, y_side

    def _resized_handle(self, point: QgsPointXY, symmetric: bool) -> int:
        # The active marker changes sides if the pointer crosses the anchor.
        sides = self._resize_sides(point, symmetric)
        if len(sides) == 1:
            return (7, 4, 5, 6)[sides[0]]  # West, south, east, north.
        x_side, y_side = sides
        if x_side == 0:
            return 3 if y_side == 3 else 0
        return 2 if y_side == 3 else 1

    def _snap_draft(
        self,
        draft: QgsRectangle,
        point: QgsPointXY,
        symmetric: bool,
        proportional: bool,
        domain: QgsRectangle,
    ) -> Tuple[QgsRectangle, SnappedEdges]:
        if self._drag_handle is None or self._extent is None:
            raise RuntimeError("Missing extent or drag handle")
        targets = self._snap_targets
        if not self._snap_enabled or targets is None or draft.isEmpty():
            return draft, SnappedEdges.NONE
        moving = self._drag_handle == 8
        sides = (
            (0, 1, 2, 3) if moving else self._resize_sides(point, symmetric)
        )

        transform = self._transform()
        map_to_pixel = self._canvas.getCoordinateTransform()

        def project(vertex: QgsPointXY) -> QgsPointXY:
            return map_to_pixel.transform(transform.transform(vertex))

        matches = targets.matches(
            draft, sides, project, QRectF(self._canvas.viewport().rect())
        )
        if proportional and not moving:
            # One matched axis sets the scale; snapping both could break the ratio.
            for match in sorted(
                matches, key=lambda candidate: candidate.distance
            ):
                scaled = self._proportional_extent(
                    point, symmetric, domain, match
                )
                bounds = list(rectangle_bounds(scaled))
                coordinate = bounds[match.side]
                if not scaled.isEmpty() and math.isclose(
                    coordinate, match.coordinate, rel_tol=0, abs_tol=1e-12
                ):
                    # The ratio calculation can introduce roundoff. Store the
                    # matched XYZ boundary exactly for the tile index search.
                    bounds[match.side] = match.coordinate
                    snapped_edges = SnappedEdges(1 << match.side)
                    if symmetric:
                        opposite = (match.side + 2) % 4
                        aligned = targets.aligned_coordinate(
                            opposite, bounds[opposite]
                        )
                        if aligned is not None:
                            bounds[opposite] = aligned
                            snapped_edges |= SnappedEdges(1 << opposite)
                    return QgsRectangle(*bounds), snapped_edges
            return draft, SnappedEdges.NONE

        bounds = list(rectangle_bounds(draft))
        limits = rectangle_bounds(domain)
        snapped_edges = SnappedEdges.NONE
        for match in matches:
            side = match.side
            opposite = (side + 2) % 4
            axis = side % 2
            correction = match.coordinate - bounds[side]
            new_opposite = bounds[opposite]
            if moving and axis == 1 and self._preserve_tile_height():
                original = rectangle_bounds(self._extent)
                new_opposite = latitude_from_mercator_y(
                    mercator_y_from_latitude(match.coordinate)
                    + (
                        mercator_y_from_latitude(original[opposite])
                        - mercator_y_from_latitude(original[side])
                    )
                )
            elif moving:
                new_opposite += correction
            elif symmetric:
                new_opposite -= correction
            aligned = (
                targets.aligned_coordinate(opposite, new_opposite)
                if moving or symmetric
                else None
            )
            if aligned is not None:
                new_opposite = aligned
            minimum, maximum = (
                (match.coordinate, new_opposite)
                if side < 2
                else (new_opposite, match.coordinate)
            )
            if limits[axis] <= minimum < maximum <= limits[axis + 2]:
                bounds[side], bounds[opposite] = match.coordinate, new_opposite
                snapped_edges |= SnappedEdges(1 << side)
                if aligned is not None:
                    snapped_edges |= SnappedEdges(1 << opposite)
        return QgsRectangle(*bounds), snapped_edges

    def _move_handle(
        self,
        position: QPoint,
        symmetric: bool = False,
        proportional: bool = False,
    ) -> None:
        if self._anchor is None:
            raise RuntimeError("Missing drag anchor")
        if self._drag_handle is None or self._extent is None:
            raise RuntimeError("Missing extent or drag handle")
        self._drag_position = QPoint(position)
        if position == self._drag_start_position:
            if (
                self._draft is not None
                and rectangle_bounds(self._draft)
                == rectangle_bounds(self._extent)
                and self._draft_snapped_edges == self._snapped_edges
            ):
                return
            self._draft = QgsRectangle(self._extent)
            self._draft_snapped_edges = self._snapped_edges
            self._update_items()
            self._set_handle_highlight(self._drag_handle, pressed=True)
            self._set_resize_cursor(self._drag_handle)
            if not self._preview_timer.isActive():
                self._preview_timer.start()
            return
        try:
            point = self._canvas.getCoordinateTransform().toMapCoordinates(
                position.x(), position.y()
            )
            if self._canvas.mapSettings().destinationCrs() == (
                QgsCoordinateReferenceSystem.fromEpsgId(3857)
            ):
                # Clamp before inverse projection, which wraps longitudes for
                # pointers beyond the Web Mercator world boundary.
                half_world = WEB_MERCATOR_WORLD_WIDTH / 2
                point = QgsPointXY(
                    max(-half_world, min(half_world, point.x())),
                    max(-half_world, min(half_world, point.y())),
                )
            point = self._transform().transform(
                point, Qgis.TransformDirection.Reverse
            )
            if not math.isfinite(point.x()) or not math.isfinite(point.y()):
                return
            domain = compute_target_extent(QgsRectangle(-180, -90, 180, 90))
            point = QgsPointXY(
                max(domain.xMinimum(), min(domain.xMaximum(), point.x())),
                max(domain.yMinimum(), min(domain.yMaximum(), point.y())),
            )
            if self._drag_handle == 8:
                self._draft = self._translated_extent(point, domain)
            elif proportional:
                self._draft = self._proportional_extent(
                    point, symmetric, domain
                )
            elif symmetric:
                # Mirror around the original WGS84 center, limiting both sides
                # together so a world boundary cannot shift the center.
                center = self._extent.center()
                half_width = min(
                    abs(point.x() - center.x()),
                    max(0.0, center.x() - domain.xMinimum()),
                    max(0.0, domain.xMaximum() - center.x()),
                )
                half_height = min(
                    abs(point.y() - center.y()),
                    max(0.0, center.y() - domain.yMinimum()),
                    max(0.0, domain.yMaximum() - center.y()),
                )
                self._draft = QgsRectangle(self._extent)
                if self._drag_handle not in (4, 6):
                    self._draft.setXMinimum(center.x() - half_width)
                    self._draft.setXMaximum(center.x() + half_width)
                if self._drag_handle not in (5, 7):
                    self._draft.setYMinimum(center.y() - half_height)
                    self._draft.setYMaximum(center.y() + half_height)
            elif self._drag_handle in (4, 6):
                # Bottom/top handles preserve both longitude bounds exactly.
                fixed_y = (
                    self._extent.yMaximum()
                    if self._drag_handle == 4
                    else self._extent.yMinimum()
                )
                self._draft = QgsRectangle(
                    self._extent.xMinimum(),
                    min(fixed_y, point.y()),
                    self._extent.xMaximum(),
                    max(fixed_y, point.y()),
                )
            elif self._drag_handle in (5, 7):
                # Right/left handles preserve both latitude bounds exactly.
                fixed_x = (
                    self._extent.xMinimum()
                    if self._drag_handle == 5
                    else self._extent.xMaximum()
                )
                self._draft = QgsRectangle(
                    min(fixed_x, point.x()),
                    self._extent.yMinimum(),
                    max(fixed_x, point.x()),
                    self._extent.yMaximum(),
                )
            else:
                self._draft = QgsRectangle(self._anchor, point)
            self._draft, snapped_edges = self._snap_draft(
                self._draft, point, symmetric, proportional, domain
            )
            self._draft_snapped_edges = snapped_edges | retain_snapped_edges(
                self._snapped_edges,
                rectangle_bounds(self._extent),
                rectangle_bounds(self._draft),
            )
            self._update_items()
            handle = self._drag_handle
            if handle != 8:
                handle = self._resized_handle(point, symmetric)
                self._set_handle_highlight(handle, pressed=True)
            self._set_resize_cursor(handle)
            if not self._preview_timer.isActive():
                self._preview_timer.start()
        except QgsCsException:
            pass

    def eventFilter(
        self, watched: Optional[QObject], event: Optional[QEvent]
    ) -> bool:
        if self._unloaded or event is None:
            return False
        if not self._drag_pressed and not isinstance(
            self._canvas.mapTool(), QgsMapToolPan
        ):
            return False
        if self._polygon is not None:
            return self._polygon_event(event)
        if (
            isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and self._drag_pressed
        ):
            # Also consume the release after Escape/cancellation: the active
            # map tool never received the press and must not see its release.
            self._drag_pressed = False
            if self._anchor is not None:
                self._move_handle(
                    event.pos(),
                    bool(
                        event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    ),
                    bool(
                        event.modifiers() & Qt.KeyboardModifier.ControlModifier
                    ),
                )
                extent = self._draft
                snapped_edges = self._draft_snapped_edges
                self._end_drag(restore_preview=False)
                if (
                    extent is not None
                    and not extent.isEmpty()
                    and self._extent is not None
                    and (
                        rectangle_bounds(extent)
                        != rectangle_bounds(self._extent)
                        or snapped_edges != self._snapped_edges
                    )
                ):
                    self.extentChanged.emit(extent, snapped_edges)
                elif self._extent is not None:
                    self.extentPreviewChanged.emit(
                        QgsRectangle(self._extent), self._snapped_edges
                    )
            self._set_hover_handle(self._hit_handle(event.pos()))
            return True
        if event.type() in (QEvent.Type.UngrabMouse, QEvent.Type.Hide):
            self._drag_pressed = False
            if self.editing:
                self._cancel_drag()
            else:
                self._set_hover_handle(None)
            return False
        if not self._visible:
            return False
        if isinstance(event, QKeyEvent):
            if self._anchor is not None and event.key() == Qt.Key.Key_Escape:
                self._cancel_drag()
                return True
            if (
                self._anchor is not None
                and self._drag_position is not None
                and event.key() in (Qt.Key.Key_Shift, Qt.Key.Key_Control)
                and event.type()
                in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease)
            ):
                modifiers = event.modifiers()
                flag = (
                    Qt.KeyboardModifier.ShiftModifier
                    if event.key() == Qt.Key.Key_Shift
                    else Qt.KeyboardModifier.ControlModifier
                )
                if event.type() == QEvent.Type.KeyPress:
                    modifiers |= flag
                else:
                    modifiers &= ~flag
                self._move_handle(
                    self._drag_position,
                    bool(modifiers & Qt.KeyboardModifier.ShiftModifier),
                    bool(modifiers & Qt.KeyboardModifier.ControlModifier),
                )
                return True
            return False
        if not isinstance(event, QMouseEvent):
            if event.type() == QEvent.Type.Leave and self._anchor is None:
                self._set_hover_handle(None)
            return False
        position = event.pos()
        if event.type() == QEvent.Type.MouseButtonPress:
            if (
                self._drag_pressed
                or event.buttons() != Qt.MouseButton.LeftButton
            ):
                return False
            handle = self._hit_handle(position)
            if handle is None:
                return False
            if self._extent is None:
                raise RuntimeError("Missing extent for the current edit")
            if handle == 8:
                try:
                    point = (
                        self._canvas.getCoordinateTransform().toMapCoordinates(
                            position.x(), position.y()
                        )
                    )
                    anchor = self._transform().transform(
                        point, Qgis.TransformDirection.Reverse
                    )
                except QgsCsException:
                    return False
                if not math.isfinite(anchor.x()) or not math.isfinite(
                    anchor.y()
                ):
                    return False
            else:
                anchor = self._corners(self._extent)[(handle + 2) % 4]
            self._drag_handle = handle
            self._drag_position = QPoint(position)
            self._drag_start_position = QPoint(position)
            if self._snap_enabled:
                # Freeze the viewport and detail level, not the starting extent.
                self._snap_targets = self._get_snap_targets()
            self._anchor = anchor
            self._drag_pressed = True
            self._draft = QgsRectangle(self._extent)
            self._draft_snapped_edges = self._snapped_edges
            self._set_handle_highlight(handle, pressed=True)
            self.editingChanged.emit(True)
            self._set_resize_cursor(handle)
            self._canvas.setFocus(Qt.FocusReason.MouseFocusReason)
            return True
        if event.type() == QEvent.Type.MouseMove:
            if self._drag_pressed:
                if event.buttons() != Qt.MouseButton.LeftButton:
                    return False
                if self._anchor is not None:
                    self._move_handle(
                        position,
                        bool(
                            event.modifiers()
                            & Qt.KeyboardModifier.ShiftModifier
                        ),
                        bool(
                            event.modifiers()
                            & Qt.KeyboardModifier.ControlModifier
                        ),
                    )
                return True
            if event.buttons() == Qt.MouseButton.NoButton:
                self._set_hover_handle(self._hit_handle(position))
            return False
        return False
