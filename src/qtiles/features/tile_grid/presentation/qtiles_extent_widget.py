from typing import Optional, cast

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsGeometry,
    QgsMapLayerUtils,
    QgsMapSettings,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgisInterface, QgsExtentWidget, QgsMapTool
from qgis.PyQt.QtCore import QCoreApplication, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QAction, QToolButton, QWidget
from qgis.utils import iface as qgis_iface

from qtiles.features.tile_grid.infrastructure.extent import (
    compute_target_extent,
)
from qtiles.features.tile_grid.infrastructure.polygon import (
    project_polygon,
    within_xyz_world,
)
from qtiles.features.tile_grid.presentation.extent_draw_tool import (
    ExtentDrawTool,
)
from qtiles.features.tile_grid.presentation.tile_grid_renderer import (
    PREVIEW_LAYER_PROPERTY,
    WEB_MERCATOR_WORLD_WIDTH,
)
from qtiles.platform.qt.qobject import is_qobject_alive
from qtiles.plugin.logging import logger
from qtiles.ui_kit.icons.qgis import qgis_icon

iface = cast(QgisInterface, qgis_iface)


class QTilesExtentWidget(QgsExtentWidget):
    """
    Condensed extent selection widget used in QTiles plugin.
    """

    drawingStarted = pyqtSignal()  # pyright: ignore[reportCallIssue]
    drawingFinished = pyqtSignal()  # pyright: ignore[reportCallIssue]
    drawingPreviewChanged = pyqtSignal(QgsRectangle)  # pyright: ignore[reportCallIssue]
    polygonSelected = pyqtSignal(QgsGeometry, QgsVectorLayer)  # pyright: ignore[reportCallIssue]
    polygonSelectionError = pyqtSignal(str)  # pyright: ignore[reportCallIssue]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """
        Create a new extent widget with condensed UI style.

        :param parent: Optional parent widget.
        """
        super().__init__(parent)

        self._map_canvas = iface.mapCanvas()
        if self._map_canvas is None:
            raise RuntimeError("QGIS map canvas is unavailable")
        self._draw_tool = ExtentDrawTool(self._map_canvas)
        self._draw_tool.setParent(self)
        self._previous_map_tool: Optional[QgsMapTool] = None
        self._draw_tool.drawingStarted.connect(self.drawingStarted)
        self._draw_tool.extentDrawn.connect(self._accept_drawn_extent)
        self._draw_tool.extentPreviewChanged.connect(
            self._preview_drawn_extent
        )
        self._draw_tool.cancelRequested.connect(self.cancel_drawing)
        self._draw_tool.deactivated.connect(self._drawing_finished)

        self.setMapCanvas(self._map_canvas)
        self.setOutputCrs(QgsCoordinateReferenceSystem.fromEpsgId(4326))
        self.clear()

        self.__extend_toolbutton_menu()
        self._configure_extent_button()

    def _configure_extent_button(self) -> None:
        # The base widget's C++ connections do not dispatch Python overrides.
        # Keep QGIS's menu, but connect the rectangle action to the QTiles tool.
        button = self.findChild(QToolButton, "mCondensedToolButton")
        if button is None:
            return
        button.clicked.disconnect()
        action_text = QCoreApplication.translate(
            "QgsExtentWidget", "Use Current Map Canvas Extent"
        )
        draw_text = QCoreApplication.translate(
            "QgsExtentWidget", "Draw on Map Canvas"
        )
        for action in self.findChildren(QAction):
            if action.text() == action_text:
                action.triggered.disconnect()
                action.triggered.connect(self._set_canvas_extent)
            elif action.text() == draw_text:
                action.triggered.disconnect()
                action.triggered.connect(self._start_drawing)
                action.setIcon(qgis_icon("mActionRectangleExtent.svg"))
                button.setDefaultAction(action)
                button.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonIconOnly
                )
                button.setPopupMode(
                    QToolButton.ToolButtonPopupMode.MenuButtonPopup
                )

    def _start_drawing(self) -> None:
        if self._draw_tool.isActive():
            return
        self._previous_map_tool = self._map_canvas.mapTool()
        self.toggleDialogVisibility.emit(False)
        self._map_canvas.setMapTool(self._draw_tool)
        self._map_canvas.setFocus(Qt.FocusReason.MouseFocusReason)

    def _accept_drawn_extent(self, extent: QgsRectangle) -> None:
        bounded = self._bounded_extent(
            extent, self._map_canvas.mapSettings().destinationCrs()
        )
        if bounded is not None:
            self.setOutputExtentFromUser(bounded, self.outputCrs())
        self.cancel_drawing()

    def _preview_drawn_extent(self, extent: QgsRectangle) -> None:
        bounded = self._bounded_extent(
            extent, self._map_canvas.mapSettings().destinationCrs()
        )
        self.drawingPreviewChanged.emit(
            bounded if bounded is not None else QgsRectangle()
        )

    def cancel_drawing(self) -> None:
        """Leave drawing mode and restore the previous map tool."""
        if not self._draw_tool.isActive():
            return
        previous = self._previous_map_tool
        if not is_qobject_alive(previous):
            self._map_canvas.unsetMapTool(self._draw_tool)
            if self._map_canvas.mapTool() is None:
                pan = iface.actionPan()
                if pan is not None:
                    pan.trigger()
        else:
            self._map_canvas.setMapTool(previous)

    def _drawing_finished(self) -> None:
        self._previous_map_tool = None
        self.drawingFinished.emit()
        self.toggleDialogVisibility.emit(True)

    def unload_drawing(self) -> None:
        """Release drawing resources without reopening the closing dialog."""
        self._draw_tool.deactivated.disconnect(self._drawing_finished)
        self.cancel_drawing()
        self._draw_tool.unload()

    def _set_canvas_extent(self) -> None:
        settings = QgsMapSettings(self._map_canvas.mapSettings())
        settings.setRotation(0)
        self._set_bounded_extent(
            settings.visibleExtent(), settings.destinationCrs()
        )

    def set_initial_canvas_extent(self) -> None:
        """Select the central 80% of the canvas dimensions on dialog creation."""
        settings = QgsMapSettings(self._map_canvas.mapSettings())
        settings.setRotation(0)
        extent = QgsRectangle(settings.visibleExtent())
        extent.scale(0.8)
        self._set_bounded_extent(extent, settings.destinationCrs())

    def _set_bounded_extent(
        self, extent: QgsRectangle, crs: QgsCoordinateReferenceSystem
    ) -> None:
        bounded = self._bounded_extent(extent, crs)
        if bounded is None:
            self.clear()
        else:
            self.setOutputExtentFromUser(bounded, self.outputCrs())

    def _bounded_extent(
        self, extent: QgsRectangle, crs: QgsCoordinateReferenceSystem
    ) -> Optional[QgsRectangle]:
        if crs == QgsCoordinateReferenceSystem.fromEpsgId(3857):
            half_world = WEB_MERCATOR_WORLD_WIDTH / 2
            extent = extent.intersect(
                QgsRectangle(-half_world, -half_world, half_world, half_world)
            )
        elif crs == QgsCoordinateReferenceSystem.fromEpsgId(4326):
            extent = compute_target_extent(extent)
        if extent.isEmpty() or not extent.isFinite():
            return None
        try:
            transform = QgsCoordinateTransform(
                crs, self.outputCrs(), QgsProject.instance()
            )
            extent = compute_target_extent(
                transform.transformBoundingBox(extent)
            )
        except QgsCsException:
            logger.exception("Failed to transform tile selection extent")
            return None
        return None if extent.isEmpty() or not extent.isFinite() else extent

    def __extend_toolbutton_menu(self) -> None:
        """
        Extends the internal tool button menu with custom actions.
        """
        buttons = self.findChildren(QToolButton)
        if not buttons:
            return

        menu = buttons[0].menu()
        if menu is None:
            return

        menu.addSeparator()
        menu.setToolTipsVisible(True)

        action_visible_extent = QAction(
            qgis_icon("mActionZoomFullExtent.svg"),
            self.tr("Extent of visible layers"),
            self,
        )
        action_visible_extent.setToolTip(
            self.tr("Use the bounds of visible layers.")
        )
        action_visible_extent.triggered.connect(
            self._set_visible_layers_extent
        )

        action_project_extent = QAction(
            qgis_icon("mIconQgsProjectFile.svg"),
            self.tr("Full project extent"),
            self,
        )
        action_project_extent.setToolTip(
            self.tr("Use the bounds of all project layers.")
        )
        action_project_extent.triggered.connect(self._set_project_extent)

        menu.addAction(action_visible_extent)
        menu.addAction(action_project_extent)
        self._selected_feature_action = menu.addAction(
            qgis_icon("mActionSelect.svg"),
            self.tr("Use selected feature"),
        )
        self._selected_feature_action.setToolTip(
            self.tr("Select one polygon feature in the current layer.")
        )
        self._selected_feature_action.triggered.connect(
            self._use_selected_feature
        )
        menu.aboutToShow.connect(self._update_selected_feature_action)
        self._update_selected_feature_action()

    def _selected_polygon_layer(self) -> Optional[QgsVectorLayer]:
        layer = self._map_canvas.currentLayer()
        if (
            isinstance(layer, QgsVectorLayer)
            and layer.isValid()
            and layer.geometryType() == Qgis.GeometryType.Polygon
            and layer.selectedFeatureCount() == 1
        ):
            return layer
        return None

    def _update_selected_feature_action(self) -> None:
        self._selected_feature_action.setEnabled(
            self._selected_polygon_layer() is not None
        )

    def _use_selected_feature(self) -> None:
        layer = self._selected_polygon_layer()
        if layer is None:
            return
        feature = next(layer.getSelectedFeatures(), None)
        if feature is not None:
            geometry = feature.geometry()
            try:
                if not geometry.isEmpty() and geometry.isGeosValid():
                    polygon = project_polygon(geometry, layer.crs())
                    if (
                        polygon.isGeosValid()
                        and not within_xyz_world(polygon).isEmpty()
                    ):
                        self.polygonSelected.emit(polygon, layer)
                        return
            except (QgsCsException, ValueError):
                logger.exception("Could not prepare the selected polygon")
        self.polygonSelectionError.emit(
            self.tr(
                "The selected feature must contain a valid polygon within the tile grid."
            )
        )

    def _set_visible_layers_extent(self) -> None:
        """
        Sets the extent to the combined extent of all visible layers.
        """
        # Transform each source extent directly to the output CRS. Going via
        # the canvas CRS can distort a worldwide extent or wrap longitudes.
        crs = self.outputCrs()
        layers = [
            layer
            for layer in self._map_canvas.layers()
            if not layer.customProperty(PREVIEW_LAYER_PROPERTY, False)
        ]
        if not layers:
            return
        extent = QgsMapLayerUtils.combinedExtent(
            layers, crs, QgsProject.instance().transformContext()
        )

        self._set_bounded_extent(extent, crs)

    def _set_project_extent(self) -> None:
        """
        Sets the extent to the full extent of the QGIS project,
        regardless of layer visibility.
        """
        extent = QgsProject.instance().viewSettings().fullExtent()
        self._set_bounded_extent(extent, extent.crs())
