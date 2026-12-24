import math
from dataclasses import dataclass, replace
from typing import List, Optional, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsLabelingResults,
    QgsMapSettings,
    QgsPointXY,
)
from qgis.gui import QgsMapCanvas, QgsMapCanvasItem
from qgis.PyQt.QtCore import QRectF, Qt
from qgis.PyQt.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QTransform,
)
from qgis.PyQt.QtWidgets import QStyleOptionGraphicsItem, QWidget

from qtiles.features.tile_grid.domain.inventory import (
    WORLD_WIDTH,
)

from .grid_lines import GridLine

GRID_COLOR = "#176fc1"


@dataclass(frozen=True)
class GridStyle:
    width: float
    opacity: float
    dash: Tuple[float, ...]


def level_style(z: int, current: int) -> GridStyle:
    """Give current-level styling priority on inherited XYZ boundaries."""
    distance = z - current
    # Every ancestor boundary is also a current-level boundary. Geometry keeps
    # its unique ancestor owner, but must not retain the ancestor's weaker pen.
    if distance <= 0:
        return GridStyle(1.6, 0.9, ())
    if distance == 1:
        return GridStyle(1.0, 0.65, (6, 3))
    if distance == 2:
        return GridStyle(1.0, 0.5, (3, 3))
    return GridStyle(1.0, max(0.22, 0.4 - 0.04 * (distance - 3)), (1, 3))


class GridCanvasItem(QgsMapCanvasItem):
    """Paint a viewport-sized set of continuous lines without polygon borders.

    :param canvas: Canvas owning the graphics scene; controller removes the item.
    """

    def __init__(self, canvas: QgsMapCanvas) -> None:
        super().__init__(canvas)
        self._canvas = canvas
        self._paths: List[Tuple[QPainterPath, GridStyle, float]] = []
        self._map_paths: List[Tuple[QPainterPath, GridStyle, float]] = []
        self._path_crs = canvas.mapSettings().destinationCrs()
        self.grid_lines: Tuple[GridLine, ...] = ()
        self._label_image = QImage()
        self._label_settings: Optional[QgsMapSettings] = None
        self._label_results: Optional[QgsLabelingResults] = None
        self.setZValue(900)
        self.hide()

    def boundingRect(self) -> QRectF:
        return QRectF(
            -2,
            -2,
            self._canvas.viewport().width() + 4,
            self._canvas.viewport().height() + 4,
        )

    def set_labels(
        self,
        image: QImage,
        settings: QgsMapSettings,
        results: Optional[QgsLabelingResults],
    ) -> None:
        """Replace the label overlay only after a complete PAL render."""
        self._label_image = image
        self._label_settings = settings
        self._label_results = results
        self.update()

    def clear_labels(self) -> None:
        if self._label_settings is None:
            return
        self._label_image = QImage()
        self._label_settings = None
        self._label_results = None
        self.update()

    def _label_transform(
        self, settings: QgsMapSettings
    ) -> Optional[QTransform]:
        rendered = self._label_settings
        if (
            rendered is None
            or rendered.destinationCrs() != settings.destinationCrs()
        ):
            return None
        inverse, valid = rendered.mapToPixel().transform().inverted()
        return inverse * settings.mapToPixel().transform() if valid else None

    def updatePosition(self) -> None:
        # QGIS calls this synchronously on extent changes, before the deferred
        # visibility rebuild. Reproject cached paths instead of showing a frame
        # with screen coordinates from the previous extent.
        settings = self._canvas.mapSettings()
        if settings.destinationCrs() != self._path_crs:
            self._paths = []
        else:
            transform = settings.mapToPixel().transform()
            resolution = max(settings.mapUnitsPerPixel(), 1e-12)
            self._paths = [
                (transform.map(path), style, phase / resolution)
                for path, style, phase in self._map_paths
            ]
        self.prepareGeometryChange()
        self.setPos(0, 0)
        self.update()

    def set_lines(
        self,
        lines: Tuple[GridLine, ...],
        current: int,
        settings: QgsMapSettings,
        transform: QgsCoordinateTransform,
    ) -> None:
        paths = []
        projected_lines = []
        map_to_pixel = settings.mapToPixel()
        geographic = (
            settings.destinationCrs()
            == QgsCoordinateReferenceSystem.fromEpsgId(4326)
        )
        for line in sorted(lines, key=lambda boundary: -boundary.z):
            path = QPainterPath()

            def project(value: float) -> QgsPointXY:
                point = (
                    QgsPointXY(line.coordinate, value)
                    if line.vertical
                    else QgsPointXY(value, line.coordinate)
                )
                screen = map_to_pixel.transform(transform.transform(point))
                if not math.isfinite(screen.x()) or not math.isfinite(
                    screen.y()
                ):
                    raise ValueError("Non-finite grid projection")
                return screen

            def curve(
                start: float,
                end: float,
                first: QgsPointXY,
                last: QgsPointXY,
                depth: int = 0,
            ) -> List[QgsPointXY]:
                # Check quarter points too: a midpoint alone misses symmetric
                # bends. Collinearity, not linear parameterization, matters
                # (Mercator latitude is nonlinear even on a straight line).
                probes = [
                    project(start + (end - start) * fraction)
                    for fraction in (0.25, 0.5, 0.75)
                ]
                delta_x, delta_y = last.x() - first.x(), last.y() - first.y()
                squared = delta_x * delta_x + delta_y * delta_y
                flat = True
                previous = 0.0
                for point in probes:
                    fraction = (
                        (point.x() - first.x()) * delta_x
                        + (point.y() - first.y()) * delta_y
                    ) / max(squared, 1e-20)
                    distance = math.hypot(
                        point.x() - first.x() - fraction * delta_x,
                        point.y() - first.y() - fraction * delta_y,
                    )
                    if distance > 0.2 or fraction < previous or fraction > 1:
                        flat = False
                    previous = fraction
                if flat:
                    return [first, last]
                if depth >= 10:
                    return [first] + probes + [last]
                middle = (start + end) / 2
                return curve(start, middle, first, probes[1], depth + 1)[
                    :-1
                ] + curve(middle, end, probes[1], last, depth + 1)

            try:
                first, last = project(line.start), project(line.end)
                points = (
                    [first, last]
                    if transform.isShortCircuited() or geographic
                    else curve(line.start, line.end, first, last)
                )
                path.moveTo(points[0].x(), points[0].y())
                for point in points[1:]:
                    path.lineTo(point.x(), point.y())
                style = level_style(line.z, current)
                if line.dimmed:
                    style = replace(style, opacity=0.3)
                # Anchor dash phase to world coordinates, not to viewport or
                # tile corners. In Mercator this is exact under pan/rotation.
                phase = (line.start + WORLD_WIDTH / 2) / max(
                    settings.mapUnitsPerPixel(), 1e-12
                )
                if geographic:
                    # Both meridians and parallels are straight in EPSG:4326.
                    # Their projected length from the world origin is exact;
                    # no densification or numerical integration is needed.
                    origin = transform.transform(
                        QgsPointXY(line.coordinate, -WORLD_WIDTH / 2)
                        if line.vertical
                        else QgsPointXY(-WORLD_WIDTH / 2, line.coordinate)
                    )
                    beginning = transform.transform(
                        QgsPointXY(line.coordinate, line.start)
                        if line.vertical
                        else QgsPointXY(line.start, line.coordinate)
                    )
                    phase = math.hypot(
                        beginning.x() - origin.x(), beginning.y() - origin.y()
                    ) / max(settings.mapUnitsPerPixel(), 1e-12)
                elif not transform.isShortCircuited() and style.dash:
                    # Test the anchor interval independently: a straight visible
                    # segment does not imply a straight world-spanning curve.
                    phase = 0.0
                    try:
                        origin = -WORLD_WIDTH / 2
                        anchor = curve(
                            origin,
                            line.start,
                            project(origin),
                            first,
                            depth=10,
                        )
                        if len(anchor) == 2:
                            phase = math.hypot(
                                first.x() - anchor[0].x(),
                                first.y() - anchor[0].y(),
                            )
                        else:
                            # Preserve the bounded length approximation for
                            # curved world-spanning anchors; recursive refinement
                            # here would spend work far outside the viewport.
                            anchor = [
                                project(
                                    origin + (line.start - origin) * index / 64
                                )
                                for index in range(65)
                            ]
                            phase += sum(
                                math.hypot(b.x() - a.x(), b.y() - a.y())
                                for a, b in zip(anchor, anchor[1:])
                            )
                    except (QgsCsException, ValueError):
                        # A valid viewport can coexist with an invalid world
                        # anchor outside a regional projection's domain.
                        phase = 0.0
                paths.append((path, style, phase))
                projected_lines.append(line)
            except (QgsCsException, ValueError):
                continue
        self.prepareGeometryChange()
        inverse, invertible = map_to_pixel.transform().inverted()
        self.grid_lines = tuple(projected_lines) if invertible else ()
        self._path_crs = settings.destinationCrs()
        self._map_paths = (
            [
                (inverse.map(path), style, phase * settings.mapUnitsPerPixel())
                for path, style, phase in paths
            ]
            if invertible
            else []
        )
        self.updatePosition()

    def paint(
        self,
        painter: Optional[QPainter],
        option: Optional[QStyleOptionGraphicsItem] = None,
        widget: Optional[QWidget] = None,
    ) -> None:
        if painter is None:
            return
        painter.save()
        painter.setClipRect(self.boundingRect())
        settings = self._canvas.mapSettings()
        label_transform = self._label_transform(settings)
        painter.save()
        # Keep grid lines from crossing through translucent label cards.
        results = self._label_results
        if label_transform is not None and results is not None:
            clip = QPainterPath()
            clip.addRect(self.boundingRect())
            cards = QPainterPath()
            transform = settings.mapToPixel()
            for label in results.allLabels():
                polygon = label.labelGeometry.asPolygon()
                if not polygon or not polygon[0]:
                    continue
                points = [transform.transform(point) for point in polygon[0]]
                left, right = (
                    min(point.x() for point in points),
                    max(point.x() for point in points),
                )
                top, bottom = (
                    min(point.y() for point in points),
                    max(point.y() for point in points),
                )
                cards.addRect(
                    QRectF(
                        left - 5, top - 4, right - left + 10, bottom - top + 8
                    )
                )
            painter.setClipPath(
                clip.subtracted(cards), Qt.ClipOperation.IntersectClip
            )
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for path, style, phase in self._paths:
            color = QColor(GRID_COLOR)
            color.setAlphaF(style.opacity)
            pen = QPen(color)
            pen.setWidthF(style.width)
            pen.setCosmetic(True)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            if style.dash:
                pen.setDashPattern(list(style.dash))
                pen.setDashOffset((phase / style.width) % sum(style.dash))
            painter.setPen(pen)
            painter.drawPath(path)
        painter.restore()
        if label_transform is not None:
            painter.setWorldTransform(label_transform, True)
            painter.drawImage(0, 0, self._label_image)
        painter.restore()
