from typing import List

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsGeometry,
    QgsMapLayer,
    QgsMapRendererCustomPainterJob,
    QgsMapSettings,
    QgsProject,
    QgsRectangle,
)
from qgis.PyQt.QtCore import (
    QRectF,
    QSize,
    Qt,
)
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPainterPath
from qgis.utils import iface

from qtiles.features.export.infrastructure.export_layers import (
    fixed_xyz_layers,
)
from qtiles.features.export.infrastructure.options import ExportOptions
from qtiles.features.tile_grid.domain.inventory import (
    WORLD_WIDTH,
    TileBlock,
)
from qtiles.features.tile_grid.infrastructure.polygon import polygon_rings
from qtiles.platform.qgis.rendering import apply_project_scale_method


class MetatileRenderer:
    """Snapshot GUI-owned settings and render selected blocks in the worker."""

    def __init__(
        self,
        project: QgsProject,
        layers: List[QgsMapLayer],
        options: ExportOptions,
    ) -> None:
        self._tile_size = options.tile_size
        self._dpi = options.dpi
        self._clip_to_extent = options.clip_to_extent
        self._polygon = (
            QgsGeometry(options.polygon)
            if options.polygon is not None
            else None
        )
        projector = QgsCoordinateTransform(
            QgsCoordinateReferenceSystem.fromEpsgId(4326),
            QgsCoordinateReferenceSystem.fromEpsgId(3857),
            project,
        )

        canvas_settings = iface.mapCanvas().mapSettings()
        self.render_settings = QgsMapSettings(canvas_settings)

        self.render_settings.setDestinationCrs(
            QgsCoordinateReferenceSystem.fromEpsgId(3857)
        )
        self.render_settings.setLayers(layers)
        self.render_settings.setRotation(0)
        self._layers_by_zoom = fixed_xyz_layers(
            layers, options.min_zoom, options.max_zoom
        )
        self.render_settings.setOutputDpi(self._dpi)
        # Export resolution follows the requested DPI, not the canvas display.
        self.render_settings.setDpiTarget(-1)
        self.render_settings.setOutputSize(
            QSize(self._tile_size, self._tile_size)
        )
        self.render_settings.setDevicePixelRatio(1.0)
        self.render_settings.setRendererUsage(Qgis.RendererUsage.Export)
        self.render_settings.setOutputImageFormat(
            QImage.Format.Format_ARGB32_Premultiplied
        )
        apply_project_scale_method(self.render_settings, project)

        self.render_settings.setFlag(
            Qgis.MapSettingsFlag.Antialiasing, options.antialiasing
        )

        self.render_settings.setFlag(Qgis.MapSettingsFlag.DrawLabeling, True)
        self.render_settings.setFlag(
            Qgis.MapSettingsFlag.RenderMapTile,
            True,
        )

        labeling_settings = self.render_settings.labelingEngineSettings()
        labeling_settings.setFlag(
            Qgis.LabelingFlag.UsePartialCandidates, False
        )
        self.render_settings.setLabelingEngineSettings(labeling_settings)

        background_color = QColor(canvas_settings.backgroundColor())
        self._clip_background = QColor(background_color)
        self._clip_background.setAlpha(
            0 if options.image_format.lower() == "png" else 255
        )
        background_color.setAlpha(
            0 if options.is_background_transparent else 255
        )
        self._clip_extent = projector.transform(options.extent)

        self.render_settings.setBackgroundColor(background_color)

    def render(self, block: TileBlock) -> QImage:
        # Use the XYZ grid directly in EPSG:3857. The extent and image dimensions
        # grow together so a metatile keeps the resolution of an individual tile.
        half_world = WORLD_WIDTH / 2
        step = WORLD_WIDTH / (1 << block.z)
        extent = QgsRectangle(
            -half_world + block.left * step,
            half_world - (block.bottom + 1) * step,
            -half_world + (block.right + 1) * step,
            half_world - block.top * step,
        )
        size = QSize(
            (block.right - block.left + 1) * self._tile_size,
            (block.bottom - block.top + 1) * self._tile_size,
        )
        settings = QgsMapSettings(self.render_settings)
        settings.setLayers(self._layers_by_zoom[block.z])
        settings.setOutputSize(size)
        settings.setExtent(extent)
        context = QgsExpressionContext(settings.expressionContext())
        context.appendScope(
            QgsExpressionContextUtils.mapSettingsScope(settings)
        )
        settings.setExpressionContext(context)
        image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        if image.isNull():
            raise MemoryError("Could not allocate the metatile image")
        dpm = round(self._dpi / 25.4 * 1000)
        image.setDotsPerMeterX(dpm)
        image.setDotsPerMeterY(dpm)
        image.fill(Qt.GlobalColor.transparent)

        painter = QPainter(image)
        try:
            job = QgsMapRendererCustomPainterJob(settings, painter)
            job.renderSynchronously()
            if self._clip_to_extent:
                self._mask_outside_extent(painter, settings, image)
        finally:
            painter.end()
        return image

    def _mask_outside_extent(
        self, painter: QPainter, settings: QgsMapSettings, image: QImage
    ) -> None:
        # Mask after rendering so symbols and labels cannot bleed outside the
        # selected extent. Preserve the full tile dimensions and georeference.
        transform = settings.mapToPixel()
        if self._polygon is not None:
            rectangle = QgsGeometry.fromRect(settings.visibleExtent())
            if self._polygon.contains(rectangle):
                return
            interior = QPainterPath()
            # Odd-even fill preserves holes independently of ring orientation.
            interior.setFillRule(Qt.FillRule.OddEvenFill)
            section = self._polygon.intersection(rectangle)
            for part in section.asGeometryCollection():
                if part.type() == Qgis.GeometryType.Polygon:
                    for rings in polygon_rings(part):
                        for ring in rings:
                            for index, point in enumerate(ring):
                                pixel = transform.transform(point)
                                if index == 0:
                                    interior.moveTo(pixel.x(), pixel.y())
                                else:
                                    interior.lineTo(pixel.x(), pixel.y())
                            interior.closeSubpath()
            if section.lastError():
                raise ValueError(section.lastError())
        else:
            interior = QPainterPath()
            top_left = transform.transform(
                self._clip_extent.xMinimum(), self._clip_extent.yMaximum()
            )
            bottom_right = transform.transform(
                self._clip_extent.xMaximum(), self._clip_extent.yMinimum()
            )
            clip_rect = QRectF(
                top_left.x(),
                top_left.y(),
                bottom_right.x() - top_left.x(),
                bottom_right.y() - top_left.y(),
            )
            clip_rect = clip_rect.intersected(QRectF(image.rect()))
            if not clip_rect.isEmpty():
                interior.addRect(clip_rect)
        exterior = QPainterPath()
        exterior.addRect(QRectF(image.rect()))
        # The clipped rings and the image rectangle form an odd-even mask.
        # Avoid QPainterPath's boolean clipping: coincident edges along a
        # metatile boundary can invert entire sections of a complex polygon.
        exterior.addPath(interior)
        exterior.setFillRule(Qt.FillRule.OddEvenFill)
        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_Source
        )
        painter.fillPath(exterior, self._clip_background)
