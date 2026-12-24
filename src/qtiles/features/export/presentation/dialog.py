# ******************************************************************************
#
# QTiles
# ---------------------------------------------------------
# Generates tiles from QGIS project
#
# Copyright (C) 2012-2022 NextGIS (info@nextgis.com)
#
# This source is free software; you can redistribute it and/or modify it under
# the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 2 of the License, or (at your option)
# any later version.
#
# This code is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.
#
# A copy of the GNU General Public License is available on the World Wide Web
# at <http://www.gnu.org/licenses/>. You can also obtain it by writing
# to the Free Software Foundation, 51 Franklin Street, Suite 500 Boston,
# MA 02110-1335 USA.
#
# ******************************************************************************
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from qgis.gui import QgisInterface

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCsException,
    QgsGeometry,
    QgsMapLayer,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgsFileWidget, QgsGui, QgsMessageBarItem
from qgis.PyQt import uic
from qgis.PyQt.QtCore import (
    QEvent,
    QModelIndex,
    QObject,
    QSignalBlocker,
    Qt,
    QTimer,
    QUrl,
    pyqtSlot,
)
from qgis.PyQt.QtGui import (
    QDesktopServices,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QStandardItemModel,
)
from qgis.PyQt.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from qtiles.features.export.domain.constants import (
    MAX_METATILE_SIZE,
    TILE_COUNT_THRESHOLD,
)
from qtiles.features.export.domain.formats import (
    TILE_IMAGE_FORMATS,
    TilesWriterMode,
    ViewerControls,
    ViewerMode,
)
from qtiles.features.export.infrastructure import connect
from qtiles.features.export.infrastructure.export_layers import (
    shared_xyz_zoom_limits,
    validate_xyz_levels,
)
from qtiles.features.export.infrastructure.options import ExportOptions
from qtiles.features.export.infrastructure.processing_export import (
    processing_directory_available,
)
from qtiles.features.export.infrastructure.project_layer import (
    ProjectTilesetSource,
    project_tileset_provider,
    project_tileset_source,
)
from qtiles.features.export.infrastructure.restrictions import (
    OpenStreetMapRestriction,
)
from qtiles.features.export.infrastructure.settings import ExportSettings
from qtiles.features.export.infrastructure.tiling_thread import TilingThread
from qtiles.features.export.presentation.output_options import (
    UNSAFE_NAME_PATTERN,
    file_dialog_filter,
)
from qtiles.features.export.presentation.web_group import select_group
from qtiles.features.tile_grid.domain.inventory import (
    MAX_SELECTABLE_ZOOM,
    SnappedEdges,
)
from qtiles.features.tile_grid.infrastructure.extent import (
    compute_target_extent,
)
from qtiles.features.tile_grid.infrastructure.polygon import (
    geographic_polygon,
    within_xyz_world,
)
from qtiles.features.tile_grid.presentation.extent_editor import ExtentEditor
from qtiles.features.tile_grid.presentation.tile_grid_renderer import (
    TileGridRenderer,
)
from qtiles.platform.filesystem import reveal_in_file_manager
from qtiles.plugin.about import open_about
from qtiles.plugin.logging import logger
from qtiles.plugin.notifier.message_bar_notifier import MessageBarNotifier
from qtiles.shared.exceptions import (
    QTilesError,
    TileGenerationError,
    TileGenerationWarning,
)
from qtiles.ui_kit.icons.qgis import qgis_checkable_icon, qgis_icon

FORM_CLASS, _ = uic.loadUiType(
    os.path.join(os.path.dirname(__file__), "qtilesdialogbase.ui")
)


class QTilesDialog(QDialog, FORM_CLASS):
    """
    QTilesDialog is the main dialog for configuring
    and generating map tiles from a QGIS project.
    """

    def __init__(self, iface: "QgisInterface") -> None:
        """
        Initializes the QTilesDialog with the given QGIS interface.

        :param iface: The QGIS interface object for interacting with the QGIS application.
        """
        super().__init__()
        self.setupUi(self)

        self.iface = iface
        self._settings = ExportSettings()
        self._project = QgsProject.instance()
        self._form_populated = False
        self._project_reset_pending = False
        self._initial_extent_pending = False
        self._writer_mode: Optional[TilesWriterMode] = None
        self._previous_local_writer_mode: Optional[TilesWriterMode] = None
        self._browse_button: Optional[QToolButton] = None
        self._pending_project_source: Optional[ProjectTilesetSource] = None
        self._web_target: Optional[connect.WebTarget] = None
        self._web_publication: Optional[connect.WebPublication] = None
        self._web_job: Any = None
        self._web_worker: Any = None
        self._web_cancel_requested = False
        self._web_project_import: Optional[Tuple[connect.WebTarget, int]] = (
            None
        )
        self._web_project_import_timer = QTimer(self)
        self._web_project_import_timer.setSingleShot(True)
        self._web_project_import_timer.timeout.connect(
            self._import_web_resource
        )
        self._empty_web_model = QStandardItemModel(self)
        self._local_viewer = ViewerMode.NONE
        self._web_publication_mode = ViewerMode.NONE

        self.setObjectName("qtiles_main_window")
        QgsGui.enableAutoGeometryRestore(self, "qtiles_main_window")

        self.setWindowIcon(QIcon(":/plugins/qtiles/icons/qtiles.svg"))

        self.notifier = MessageBarNotifier(self, self.message_bar)

        self.output_format_combo_box.currentIndexChanged.connect(
            self.__on_output_format_changed
        )

        self.extent_widget.toggleDialogVisibility.connect(
            self.__on_extent_toggle_dialog_visibility
        )
        self.extent_widget.drawingStarted.connect(
            self._start_extent_replacement
        )
        self.extent_widget.drawingFinished.connect(
            self._finish_extent_replacement
        )

        self.button_run = self.buttonBox.addButton(
            self.tr("Create tileset"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.button_run.clicked.connect(self._on_run_button_clicked)

        self.zoom_range_slider = self.zoom_widget.slider
        self.zoom_widget.fromMapRequested.connect(self._set_zoom_from_map)
        self.zoom_widget.mapZoomRequested.connect(self._zoom_map)
        self.zoom_widget.map_zoom_slider.sliderReleased.connect(
            self._update_grid_status
        )

        self.verticalLayout_2.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.work_thread = None
        self.message_bar.widgetAdded.connect(self._update_export_status)
        self.message_bar.widgetRemoved.connect(self._update_export_status)
        self._input_messages: Dict[str, str] = {}

        self.button_close = self.buttonBox.button(
            QDialogButtonBox.StandardButton.Close
        )

        self.cmbFormat.currentIndexChanged.connect(
            self._on_tile_image_format_changed
        )

        self.about_button.clicked.connect(self.__show_about)

        self.manageGui()

        canvas = self.iface.mapCanvas()
        if canvas is None:
            raise RuntimeError("QGIS map canvas is unavailable")
        self.grid_renderer = TileGridRenderer(canvas, self)
        self.grid_renderer.update_map_zoom_estimate()
        self.extent_editor = ExtentEditor(
            canvas, self, self.grid_renderer.extent_snap_targets
        )
        self._dragged_extent: Optional[QgsRectangle] = None
        self._coverage_polygon: Optional[QgsGeometry] = None
        self._xyz_coverage: Optional[QgsGeometry] = None
        self._geographic_coverage: Optional[QgsGeometry] = None
        self._snapped_edges = SnappedEdges.NONE
        self._setting_dragged_extent = False
        self.snap_extent_button.toggled.connect(
            self._on_extent_snapping_changed
        )
        self.extent_editor.extentChanged.connect(self._set_dragged_extent)
        self.extent_editor.extentPreviewChanged.connect(
            self._preview_dragged_extent
        )
        self.extent_editor.editingChanged.connect(self._update_grid_status)
        self.extent_editor.polygonChanged.connect(self._set_polygon_extent)
        self.extent_editor.polygonPreviewChanged.connect(
            self.grid_renderer.set_polygon_draft
        )
        self.extent_widget.drawingPreviewChanged.connect(
            self._preview_dragged_extent
        )
        self.extent_widget.polygonSelected.connect(self._set_polygon_extent)
        self.extent_widget.polygonSelectionError.connect(
            self._polygon_selection_error
        )
        self._drawing_extent = False
        self._replacing_extent = False
        self.grid_renderer.changed.connect(self._update_grid_status)
        self.finished.connect(self._dispose)
        self.extent_widget.extentChanged.connect(
            self._on_extent_widget_changed
        )
        self.extent_widget.validationChanged.connect(
            self._on_extent_widget_changed
        )
        self.zoom_range_slider.rangeChanged.connect(
            self._update_grid_parameters
        )
        self.chkRenderOutsideTiles.toggled.connect(
            self._update_grid_parameters
        )
        self.clip_to_extent_checkbox.toggled.connect(
            self._update_grid_parameters
        )
        self.show_tile_grid_button.toggled.connect(
            self._on_grid_visibility_changed
        )
        self.show_extent_button.toggled.connect(
            self._on_extent_visibility_changed
        )
        self.show_tile_labels_button.toggled.connect(
            self._on_labels_visibility_changed
        )
        self.chkTMSConvention.toggled.connect(
            self.grid_renderer.set_tms_labels
        )
        # The layer tree and canvas can still be updating during project signals.
        self._project_update = QTimer(self)
        self._project_update.setSingleShot(True)
        self._project_update.timeout.connect(self._sync_project_state)
        self._project.layersAdded.connect(self._schedule_project_update)
        self._project.layersRemoved.connect(self._schedule_project_update)
        self._project.cleared.connect(self._on_project_cleared)
        self._sync_project_state()

    def _on_grid_visibility_changed(self, visible: bool) -> None:
        self._settings.show_tile_grid = visible
        self.grid_renderer.set_grid_visible(visible)

    def _on_extent_visibility_changed(self, visible: bool) -> None:
        self._settings.show_extent = visible
        self._update_grid_status()

    def _on_extent_snapping_changed(self, enabled: bool) -> None:
        self._settings.snap_extent = enabled
        self.extent_editor.set_snapping_enabled(enabled)

    def _on_labels_visibility_changed(self, visible: bool) -> None:
        self._settings.show_tile_labels = visible
        self.grid_renderer.set_labels_visible(visible)

    def _schedule_project_update(self) -> None:
        self._project_update.start(0)

    def _on_project_cleared(self) -> None:
        self._project_reset_pending = True
        self._web_project_import_timer.stop()
        self._web_project_import = None
        self._schedule_project_update()

    def _sync_project_state(self) -> None:
        has_project_layers = self._project.count() > 0
        if self.work_thread is None and self._web_job is None:
            if self._form_populated and (
                not has_project_layers or self._project_reset_pending
            ):
                self._form_populated = False
                self._initial_extent_pending = False
                self._previous_local_writer_mode = None
                self.output_format_combo_box.clear()
                self._apply_output_mode(None)
                self.leRootDir.clear()
                self.output_path_file_widget.setFilePath("")
                self.output_path_file_widget.setDefaultRoot("")
                self.extent_widget.clear()
            self._project_reset_pending = False
            if has_project_layers and not self._form_populated:
                self._form_populated = True
                self._load_settings_to_ui()
                self._initial_extent_pending = True
        self._update_grid_parameters()
        self._update_grid_status()

    def _update_grid_parameters(self) -> None:
        extent = (
            self._selected_extent()
            if self._form_populated
            and self._project.count()
            and self.extent_widget.isValid()
            and not self._replacing_extent
            else None
        )
        snapped_edges = (
            self._snapped_edges if extent is not None else SnappedEdges.NONE
        )
        self.extent_editor.set_extent(extent, snapped_edges)
        self.extent_editor.set_polygon(
            self._coverage_polygon if extent is not None else None
        )
        self.grid_renderer.set_parameters(
            extent,
            self.zoom_range_slider.lowerValue(),
            self.zoom_range_slider.upperValue(),
            self.chkRenderOutsideTiles.isChecked(),
            self.clip_to_extent_checkbox.isChecked(),
            snapped_edges=snapped_edges,
            polygon=self._xyz_coverage,
        )
        self._update_extent_editor()

    def _selected_extent(self) -> QgsRectangle:
        if self._dragged_extent is not None:
            return self._dragged_extent
        return self.extent_widget.outputExtent()

    def _on_extent_widget_changed(self) -> None:
        if self._setting_dragged_extent:
            return
        self._coverage_polygon = None
        self._xyz_coverage = None
        self._geographic_coverage = None
        self._dragged_extent = None
        self._snapped_edges = SnappedEdges.NONE
        if self.extent_widget.isValid():
            self._dismiss_input_message("polygon")
        self._update_grid_parameters()

    def _set_polygon_extent(
        self,
        polygon: QgsGeometry,
        selected_layer: Optional[QgsVectorLayer] = None,
    ) -> None:
        """Use an editable copy in EPSG:3857, retaining WGS 84 bounds for QGIS."""
        try:
            if not polygon.isGeosValid():
                raise ValueError("Invalid polygon topology")
            coverage = within_xyz_world(polygon)
            if coverage.isEmpty():
                raise ValueError("Empty polygon coverage")
            geographic = geographic_polygon(coverage)
            if geographic.isEmpty() or not geographic.boundingBox().isFinite():
                raise ValueError("Empty polygon coverage")
        except (QgsCsException, ValueError):
            self._polygon_selection_error(
                self.tr("Could not use the polygon as the export extent.")
            )
            return
        self._coverage_polygon = QgsGeometry(polygon)
        self._xyz_coverage = coverage
        self._geographic_coverage = geographic
        self._dismiss_input_message("polygon")
        self._set_dragged_extent(geographic.boundingBox(), SnappedEdges.NONE)
        if selected_layer is not None:
            selected_layer.removeSelection()

    def _polygon_selection_error(self, message: str) -> None:
        self._show_input_message("polygon", message)

    def _show_input_message(self, field: str, message: str) -> None:
        self._dismiss_input_message(field)
        self._input_messages[field] = self.notifier.display_message(
            message, level=Qgis.MessageLevel.Warning
        )

    def _dismiss_input_message(self, field: str) -> None:
        message_id = self._input_messages.pop(field, None)
        if message_id is not None:
            self.notifier.dismiss_message(message_id)

    def _set_dragged_extent(
        self, extent: QgsRectangle, snapped_edges: SnappedEdges
    ) -> None:
        self._setting_dragged_extent = True
        try:
            self.extent_widget.setOutputExtentFromUser(
                extent, QgsCoordinateReferenceSystem.fromEpsgId(4326)
            )
        finally:
            self._setting_dragged_extent = False
        # QGIS 3 reads outputExtent() from rounded text fields. Keep the exact
        # coordinates from the editor so snapped edges still match XYZ bounds.
        self._dragged_extent = QgsRectangle(extent)
        self._snapped_edges = snapped_edges
        self._dismiss_input_message("polygon")
        self._update_grid_parameters()

    def _preview_dragged_extent(
        self,
        extent: QgsRectangle,
        snapped_edges: SnappedEdges = SnappedEdges.NONE,
    ) -> None:
        # Do not write drafts back into the extent widget: that would cancel
        # the active handle drag through set_extent().
        self.grid_renderer.set_parameters(
            extent,
            self.zoom_range_slider.lowerValue(),
            self.zoom_range_slider.upperValue(),
            self.chkRenderOutsideTiles.isChecked(),
            self.clip_to_extent_checkbox.isChecked(),
            snapped_edges=snapped_edges,
        )

    def _update_extent_editor(self) -> None:
        self.extent_editor.set_visible(
            self._project.count() > 0
            and self.work_thread is None
            and not self._drawing_extent
            and self.show_extent_button.isChecked()
        )

    def _update_grid_status(self) -> None:
        renderer = self.grid_renderer
        has_project_layers = self._project.count() > 0
        source_layers = (
            [layer for layer in renderer.source_layers() if layer.isValid()]
            if has_project_layers
            else []
        )
        has_layers = bool(source_layers)
        if (
            self._initial_extent_pending
            and has_layers
            and self._form_populated
        ):
            self._initial_extent_pending = False
            if not self.extent_widget.isValid():
                self.extent_widget.set_initial_canvas_extent()

        self.zoom_widget.set_current_zoom(
            renderer.map_zoom if has_layers else None
        )
        xyz_limits = shared_xyz_zoom_limits(source_layers)
        self.zoom_widget.set_supported_limits(xyz_limits)
        running = self.work_thread is not None or self._web_job is not None
        editable = self._form_populated and has_project_layers and not running
        self.add_to_project_checkbox.setEnabled(
            editable and self._can_add_to_project
        )
        for widget in (
            self.label_4,
            self.leRootDir,
            self.label_8,
            self.output_format_combo_box,
            self.web_destination_widget,
            self.settings_tabs,
        ):
            widget.setEnabled(editable)
        local_output = self._writer_mode not in (None, TilesWriterMode.WEB)
        self.label_11.setEnabled(editable and local_output)
        self.output_path_file_widget.setEnabled(editable and local_output)
        self.show_tile_grid_button.setEnabled(renderer.preview_available)
        grid_enabled = (
            renderer.preview_available
            and self.show_tile_grid_button.isChecked()
        )
        self.show_tile_labels_button.setEnabled(grid_enabled)
        self.show_extent_button.setEnabled(
            editable and self.extent_widget.isValid()
        )
        self.snap_extent_button.setEnabled(
            has_layers
            and self.extent_widget.isValid()
            and self.show_extent_button.isChecked()
            and self._coverage_polygon is None
        )
        tooltip = ""
        if has_layers:
            self._dismiss_input_message("layers")
        if self.extent_widget.isValid():
            self._dismiss_input_message("extent")
        if renderer.ready and renderer.tile_count > 0:
            self._dismiss_input_message("tiles")
        if (
            self.zoom_range_slider.lowerValue()
            <= self.zoom_range_slider.upperValue()
        ):
            self._dismiss_input_message("zoom")
        if xyz_limits is None or (
            xyz_limits[0] <= self.zoom_range_slider.lowerValue()
            and self.zoom_range_slider.upperValue() <= xyz_limits[1]
        ):
            self._dismiss_input_message("xyz")
        if not has_project_layers:
            message = self.tr(
                "The project has no layers. Add a map layer to configure the export."
            )
        elif not has_layers:
            message = self.tr(
                "No visible layers to export. Add or enable a map layer."
            )
        elif not self.extent_widget.isValid():
            message = self.tr("Select an extent to estimate the tile count.")
        elif renderer.error:
            message = renderer.error
        elif renderer.calculating:
            message = self.tr("Calculating tiles in the selected polygon…")
        elif not renderer.ready:
            message = self.tr("Select an extent to estimate the tile count.")
        else:
            message = self.tr("Estimated export tiles: {count}").format(
                count=renderer.tile_count
            )
            tooltip = "\n".join(
                f"Z{z}: {count}"
                for z, count in renderer.counts_by_zoom.items()
            )
        if has_project_layers and not renderer.preview_available:
            message += "\n" + self.tr(
                "Grid preview is unavailable while the canvas follows a map theme."
            )
        if self.tile_count_label.text() != message:
            self.tile_count_label.setText(message)
        if self.tile_count_label.toolTip() != tooltip:
            self.tile_count_label.setToolTip(tooltip)
        self.button_run.setEnabled(
            running
            or (
                editable
                and has_layers
                and isinstance(
                    self.output_format_combo_box.currentData(), TilesWriterMode
                )
                and renderer.ready
                and renderer.tile_count > 0
                and not self.extent_editor.editing
                and not self._replacing_extent
            )
        )
        self._update_extent_editor()

    def shutdown(self) -> None:
        """Close during plugin unload without prompting for cancellation."""
        super().reject()

    def _dispose(self) -> None:
        self._web_project_import_timer.stop()
        self._web_project_import = None
        self._stop_export()
        self._web_job = None
        self._web_worker = None
        self._project_update.stop()
        self._project.layersAdded.disconnect(self._schedule_project_update)
        self._project.layersRemoved.disconnect(self._schedule_project_update)
        self._project.cleared.disconnect(self._on_project_cleared)
        self.extent_widget.unload_drawing()
        self.extent_editor.unload()
        self.grid_renderer.unload()

    def _on_run_button_clicked(self) -> None:
        """
        Start tile generation or cancel the running process.
        """
        if self._web_job is not None:
            self._cancel_web_publication()
            return
        if self.work_thread is not None:
            if self.work_thread.isRunning():
                self.work_thread.request_stop()
            return

        self._run_tiling()

    def _on_tile_image_format_changed(self) -> None:
        """
        Update UI state according to selected tile image format.
        """
        image_format = self.cmbFormat.currentData()
        is_jpg = image_format == "jpg"

        self.spnQuality.setEnabled(is_jpg)
        self.transparent_background_checkbox.setEnabled(image_format == "png")
        self.transparent_background_checkbox.setChecked(image_format == "png")

    def manageGui(self) -> None:
        """
        Configures the GUI elements based on saved settings and user input.
        """
        self.extent_groupbox.add_header_widget(self.show_extent_button)
        self.extent_groupbox.add_header_widget(self.snap_extent_button)
        self.extent_groupbox.add_content_widget(self.extent_contents)
        self.tile_levels_groupbox.add_header_widget(self.show_tile_grid_button)
        self.tile_levels_groupbox.add_header_widget(
            self.show_tile_labels_button
        )
        self.tile_levels_groupbox.add_content_widget(self.zoom_widget)
        self.tile_parameters_groupbox.add_content_widget(
            self.tile_parameters_contents
        )
        self.viewer_controls_group.add_content_widget(
            self.viewer_controls_contents
        )
        self.viewer_combo_box.currentIndexChanged.connect(
            self._update_viewer_controls
        )
        self._can_add_to_project = False
        self.web_destination_widget.hide()
        self.web_browse_button.setIcon(qgis_icon("mActionFileOpen.svg"))
        self.web_browse_button.clicked.connect(self._choose_web_group)
        self.web_group_combo.installEventFilter(self)
        self.viewer_combo_box.currentIndexChanged.connect(
            self._remember_publication
        )
        self._add_to_project_preference = self._settings.add_to_project
        self.add_to_project_checkbox.toggled.connect(
            self._remember_add_to_project
        )
        self.metatile_size_spin_box.setRange(1, MAX_METATILE_SIZE)
        self.prefer_processing_checkbox.setEnabled(
            processing_directory_available()
        )

        self._mobile_format_icon = QIcon(":/plugins/qtiles/icons/ngm_logo.svg")
        self.output_format_combo_box.set_width_reference(
            self.tr("NextGIS Mobile"), self._mobile_format_icon
        )

        self.show_tile_grid_button.setIcon(qgis_icon("grid.svg"))
        self.show_extent_button.setIcon(
            qgis_checkable_icon(
                "mActionHideAllLayers.svg", "mActionShowAllLayers.svg"
            )
        )
        self.show_tile_labels_button.setIcon(qgis_icon("mLayoutItemLabel.svg"))
        self.snap_extent_button.setIcon(qgis_icon("mIconSnapping.svg"))

        # The other QgsFileWidget tool button toggles link editing.
        self._browse_button = next(
            (
                button
                for button in self.output_path_file_widget.findChildren(
                    QToolButton
                )
                if button.text() == "…"
            ),
            None,
        )
        if self._browse_button is not None:
            self._browse_button.setIcon(qgis_icon("mActionFileOpen.svg"))
            # Let the browse button fill the same row as the path field.
            self._browse_button.setSizePolicy(
                self._browse_button.sizePolicy().horizontalPolicy(),
                QSizePolicy.Policy.Preferred,
            )
            self._browse_button.installEventFilter(self)
            self.web_browse_button.setSizePolicy(
                self._browse_button.sizePolicy()
            )
            self.web_browse_button.setIconSize(self._browse_button.iconSize())
        else:
            self.web_browse_button.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred
            )
        self.web_browse_button.installEventFilter(self)

        file_widget_line_edit = self.output_path_file_widget.lineEdit()
        file_widget_line_edit.installEventFilter(self)
        self.leRootDir.textChanged.connect(self._update_output_path_suggestion)
        self.leRootDir.textChanged.connect(self._on_tileset_name_changed)
        self.output_path_file_widget.fileChanged.connect(
            self._on_output_path_changed
        )

        preferred_policy = QSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
        )
        file_widget_line_edit.setSizePolicy(preferred_policy)

        self.output_path_file_widget.setConfirmOverwrite(False)
        file_widget_line_edit.setReadOnly(True)
        file_widget_line_edit.setPlaceholderText(
            self.tr("Choose where to save")
        )

        self._update_export_status()

        self.about_button.setIcon(qgis_icon("mActionPropertiesWidget.svg"))
        self.about_button.setToolTip(self.tr("About NextGIS QTiles"))
        self.about_button.setAccessibleName(self.tr("About NextGIS QTiles"))

        self.chkAntialiasing.setToolTip(
            self.tr("Smooth lines and edges in exported tiles.")
        )

        self.transparent_background_checkbox.setToolTip(
            self.tr("Save PNG tiles with a transparent background.")
        )

        self.chkRenderOutsideTiles.setToolTip(
            self.tr("Export every tile in the selected extent.")
        )

        self.chkTMSConvention.setToolTip(
            self.tr(
                "Number tile rows from bottom to top (TMS) instead of top to bottom (XYZ)."
            )
        )

        self.chkMBTilesCompression.setToolTip(
            self.tr("Reduce the MBTiles file size. Export may take longer.")
        )

        self.chkWriteJson.setToolTip(
            self.tr(
                "Write a separate JSON file for compatibility. Metadata is already included in GeoJSON."
            )
        )

        self.chkWriteOverview.setToolTip(
            self.tr("Save an image of the full tileset extent.")
        )

        self.chkWriteMapurl.setToolTip(
            self.tr(
                "Save a tile source descriptor for SMASH and Geopaparazzi. Not needed for the HTML map."
            )
        )

    def eventFilter(
        self, watched: Optional[QObject], event: Optional[QEvent]
    ) -> bool:
        button = watched if isinstance(watched, QToolButton) else None
        if (
            button is not None
            and button in (self._browse_button, self.web_browse_button)
            and event is not None
            and event.type() == QEvent.Type.Resize
            and button.maximumWidth() != button.height()
        ):
            button.setFixedWidth(button.height())

        if watched is self.web_group_combo and event is not None:
            # The combo displays the model selection; only the group picker
            # may change it, so the displayed group and export target agree.
            if isinstance(event, QMouseEvent):
                if (
                    event.type() == QEvent.Type.MouseButtonDblClick
                    and event.button() == Qt.MouseButton.LeftButton
                ):
                    self.web_browse_button.click()
                    return True
                if event.type() in (
                    QEvent.Type.MouseButtonPress,
                    QEvent.Type.MouseButtonRelease,
                ):
                    return True
            if event.type() == QEvent.Type.Wheel:
                return True
            if (
                isinstance(event, QKeyEvent)
                and event.type() == QEvent.Type.KeyPress
                and event.key()
                not in (Qt.Key.Key_Escape, Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
            ):
                if event.key() in (
                    Qt.Key.Key_Space,
                    Qt.Key.Key_Return,
                    Qt.Key.Key_Enter,
                    Qt.Key.Key_F4,
                ):
                    self.web_browse_button.click()
                return True

        if (
            isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseButtonDblClick
            and event.button() == Qt.MouseButton.LeftButton
            and watched is self.output_path_file_widget.lineEdit()
            and self._browse_button is not None
            and self._browse_button.isEnabled()
        ):
            self._browse_button.click()
            return True
        return super().eventFilter(watched, event)

    def _suggest_tileset_name(self) -> str:
        layers = self._project.mapLayers()
        candidates = [self._project.title(), self._project.baseName()]
        if len(layers) == 1:
            candidates.append(next(iter(layers.values())).name())
        for candidate in candidates:
            name = (
                UNSAFE_NAME_PATTERN.sub("_", candidate)
                .strip()[:64]
                .strip(" .")
            )
            if name:
                return name
        return self.tr("Tileset")

    def _load_settings_to_ui(self) -> None:
        """
        Load persisted plugin settings into UI widgets.
        """
        settings = self._settings
        self._local_viewer = settings.viewer_mode
        self._web_publication_mode = settings.web_publication

        self.leRootDir.setText(self._suggest_tileset_name())
        with QSignalBlocker(self.output_format_combo_box):
            self._populate_output_format_combo_box()
            self.output_format_combo_box.setCurrentIndex(-1)
        self._apply_output_mode(None)

        minimum = max(0, min(MAX_SELECTABLE_ZOOM, settings.min_zoom))
        maximum = max(minimum, min(MAX_SELECTABLE_ZOOM, settings.max_zoom))
        self.zoom_range_slider.setRange(minimum, maximum)
        self.spinbox_dpi.setValue(settings.dpi)
        self.metatile_size_spin_box.setValue(settings.metatile_size)
        self.prefer_processing_checkbox.setChecked(settings.prefer_processing)

        self.spnQuality.setValue(settings.jpg_quality)

        self.chkAntialiasing.setChecked(settings.enable_antialiasing)
        self.chkRenderOutsideTiles.setChecked(settings.render_outside_tiles)
        self.clip_to_extent_checkbox.setChecked(settings.clip_to_extent)
        with QSignalBlocker(self.show_extent_button):
            self.show_extent_button.setChecked(settings.show_extent)
        with QSignalBlocker(self.snap_extent_button):
            self.snap_extent_button.setChecked(settings.snap_extent)
        self.extent_editor.set_snapping_enabled(settings.snap_extent)
        with QSignalBlocker(self.show_tile_grid_button), QSignalBlocker(
            self.show_tile_labels_button
        ):
            self.show_tile_grid_button.setChecked(settings.show_tile_grid)
            self.show_tile_labels_button.setChecked(settings.show_tile_labels)
        for name, checked in vars(settings.viewer_controls).items():
            getattr(self, f"viewer_{name}").setChecked(checked)
        self._sync_add_to_project()
        self.grid_renderer.set_grid_visible(
            self.show_tile_grid_button.isChecked()
        )
        self.grid_renderer.set_labels_visible(
            self.show_tile_labels_button.isChecked()
        )
        self.grid_renderer.set_tms_labels(self.chkTMSConvention.isChecked())

    def _set_web_group(self, target: Optional[connect.WebTarget]) -> None:
        combo = self.web_group_combo
        previous_model = combo.model()
        if (
            previous_model is not None
            and previous_model is not self._empty_web_model
            and self._web_target is not None
        ):
            previous_model.modelReset.disconnect(
                self._forget_invalid_web_group
            )
        self._web_target = target
        if target is None:
            combo.setModel(self._empty_web_model)
            combo.setCurrentIndex(-1)
            return
        index = QModelIndex(target.index)
        model = index.model()
        if model is None:
            raise RuntimeError("The selected resource group has no model")
        combo.setModel(model)
        combo.setRootModelIndex(index.parent())
        combo.setCurrentIndex(index.row())
        model.modelReset.connect(self._forget_invalid_web_group)

    @pyqtSlot()
    def _forget_invalid_web_group(self) -> None:
        if (
            self._web_target is not None
            and not self._web_target.index.isValid()
        ):
            self._set_web_group(None)

    def _web_model(self) -> Optional[QObject]:
        self._forget_invalid_web_group()
        status = connect.connection_status()
        if status.model is None:
            self._set_web_group(None)
            self._dismiss_input_message("web_group")
            self._show_input_message("web", status.message)
            return None
        self._dismiss_input_message("web")
        return status.model

    @pyqtSlot()
    def _choose_web_group(self) -> None:
        model = self._web_model()
        if model is None:
            return
        try:
            target = select_group(self, model, self._web_target)
        except connect.WebExportUnavailable as error:
            self._show_input_message("web", str(error))
            return
        if target is not None:
            self._set_web_group(target)
            self._dismiss_input_message("web_group")

    def _check_web_target(self) -> bool:
        model = self._web_model()
        if model is None:
            return False
        if self._web_target is None:
            self._show_input_message(
                "web_group",
                self.tr("Choose a resource group for the tileset."),
            )
            return False
        try:
            connect.target_index(model, self._web_target)
        except connect.WebExportUnavailable as error:
            self._set_web_group(None)
            self._show_input_message("web_group", str(error))
            return False
        self._dismiss_input_message("web_group")
        return True

    @pyqtSlot()
    def __show_about(self) -> None:
        """
        Displays the About dialog for the QTiles plugin.
        """
        open_about(self)

    def _run_tiling(self) -> None:
        """
        Validates user input and starts the tile generation process.
        """
        try:
            self.notifier.dismiss_all()
            self._start_tiling()
        except Exception as error:
            tiling_error = TileGenerationError(
                log_message="Failed to prepare tile generation.",
                user_message=self.tr(
                    "Failed to start tile generation. Please check the input settings and try again."
                ),
            )
            tiling_error.__cause__ = error
            tiling_error.try_again = self._run_tiling
            self.notifier.dismiss_all()
            self.notifier.display_exception(tiling_error)

    def _start_tiling(self) -> None:
        if (
            not self._form_populated
            or not self._project.count()
            or self.extent_editor.editing
            or self._replacing_extent
        ):
            return
        writer_mode = self.output_format_combo_box.currentData()
        if not isinstance(writer_mode, TilesWriterMode):
            return
        self.notifier.dismiss_all()
        self._input_messages.clear()

        web = writer_mode is TilesWriterMode.WEB
        if web and not self._check_web_target():
            return
        output_path_str = self.output_path_file_widget.filePath()
        if not web and not output_path_str:
            self._show_input_message(
                "path",
                self.tr("Choose where to save the tileset."),
            )
            return

        output_path = Path(output_path_str)

        tileset_name = self.leRootDir.text()
        if not self.__is_tileset_name_valid(tileset_name):
            return

        if not self.__is_input_parameters_valid():
            return

        extent = self._selected_extent()
        target_extent = compute_target_extent(extent)
        coverage = (
            QgsGeometry(self._geographic_coverage)
            if self._geographic_coverage is not None
            else None
        )
        polygon = (
            QgsGeometry(self._xyz_coverage)
            if self._xyz_coverage is not None
            else None
        )

        layers = self.grid_renderer.source_layers()

        tms_convention = not web and self.chkTMSConvention.isChecked()
        min_zoom = self.zoom_range_slider.lowerValue()
        max_zoom = self.zoom_range_slider.upperValue()

        if not self.grid_renderer.ready:
            self._show_input_message(
                "tiles",
                self.grid_renderer.error
                or self.tr("Wait for the tile grid calculation to finish."),
            )
            return

        tiles_count = self.grid_renderer.tile_count
        if tiles_count == 0:
            self._show_input_message(
                "tiles",
                self.tr(
                    "The current map extent does not intersect with the tiles. "
                    "Please check the extent and zoom level. "
                    "This could be caused by an invalid or out-of-bounds extent."
                ),
            )
            return

        # Snapshot before entering confirmation dialogs or starting the worker.
        # Subsequent preview changes must not mutate a running export.
        tiles = self.grid_renderer.tiles(tms=tms_convention)

        if tiles_count > TILE_COUNT_THRESHOLD:
            if not self.__confirm_continue_threshold(TILE_COUNT_THRESHOLD):
                return

        layers = self.__validate_osm_restriction(layers, tiles_count)
        if layers is None:
            return

        try:
            validate_xyz_levels(layers, min_zoom, max_zoom)
        except TileGenerationError as error:
            self._input_messages["xyz"] = self.notifier.display_exception(
                error
            )
            return

        write_mapurl = (
            self.chkWriteMapurl.isEnabled() and self.chkWriteMapurl.isChecked()
        )
        viewer_mode: ViewerMode = (
            self.viewer_combo_box.currentData()
            if writer_mode.is_directory
            else ViewerMode.NONE
        )

        tileset_path = (
            output_path / tileset_name
            if writer_mode.is_directory
            else output_path
        )
        if not web and not self._confirm_overwrite(
            tileset_path,
            self.tr("tileset output directory")
            if writer_mode.is_directory
            else self.tr("tileset output file"),
        ):
            return

        self.__save_settings()
        tile_size: int = self.tile_size_combo_box.currentData()
        image_format: str = self.cmbFormat.currentData().upper()
        add_to_project = (
            self.add_to_project_checkbox.isEnabled()
            and self.add_to_project_checkbox.isChecked()
        )

        try:
            if web:
                target = self._web_target
                if target is None:
                    raise RuntimeError(
                        "No resource group selected for publication"
                    )
                self._web_publication = connect.WebPublication(
                    target,
                    tileset_name,
                    (
                        target_extent.xMinimum(),
                        target_extent.xMaximum(),
                        target_extent.yMinimum(),
                        target_extent.yMaximum(),
                    ),
                    self._web_publication_mode,
                    TemporaryDirectory(prefix="qtiles-web-"),
                    add_to_project=add_to_project,
                )
                output_path = self._web_publication.archive
            project_source = None
            if add_to_project and not web:
                project_source = project_tileset_source(
                    writer_mode,
                    tileset_path,
                    tileset_name,
                    image_format=image_format,
                    tile_size=tile_size,
                    min_zoom=min_zoom,
                    max_zoom=max_zoom,
                    tms=tms_convention,
                )
            options = ExportOptions(
                writer_mode=writer_mode,
                extent=target_extent,
                min_zoom=min_zoom,
                max_zoom=max_zoom,
                tile_size=tile_size,
                quality=self.spnQuality.value(),
                dpi=self.spinbox_dpi.value(),
                image_format=image_format,
                output_path=output_path,
                root_dir=tileset_name,
                antialiasing=self.chkAntialiasing.isChecked(),
                is_background_transparent=self.transparent_background_checkbox.isChecked(),
                tms_convention=tms_convention,
                mbtiles_compression=self.chkMBTilesCompression.isChecked(),
                json_file=self.chkWriteJson.isChecked(),
                overview=self.chkWriteOverview.isChecked(),
                map_url=write_mapurl,
                viewer_mode=viewer_mode,
                clip_to_extent=self.clip_to_extent_checkbox.isChecked(),
                render_outside_tiles=self.chkRenderOutsideTiles.isChecked(),
                metatile_size=self.metatile_size_spin_box.value(),
                prefer_processing=self.prefer_processing_checkbox.isChecked(),
                polygon=polygon,
                geographic_polygon=coverage,
                viewer_controls=self._viewer_controls(),
            )
            self.work_thread = TilingThread(tiles, layers, options)
        except Exception as error:
            self._discard_web_staging()
            self.notifier.display_exception(error)
            return

        self._pending_project_source = project_source
        self.work_thread.rangeChanged.connect(self.setProgressRange)
        self.work_thread.updateProgress.connect(self.updateProgress)
        self.work_thread.processFinished.connect(self.processFinished)
        self.work_thread.processInterrupted.connect(self.processInterrupted)
        self.work_thread.processError.connect(self.processError)
        self.button_run.setText(self.tr("Cancel"))
        self.progressBar.setRange(0, 0)
        self._update_export_status()
        self.work_thread.start_export()
        self._update_grid_status()

    def __confirm_continue_threshold(self, tiles_count_threshold: int) -> bool:
        """
        Confirms whether to proceed with tile generation
        when the estimated tile count exceeds a given threshold.

        :param tiles_count_threshold: The estimated threshold of tile count
                                      that triggers the confirmation.
        """
        reply = QMessageBox.question(
            self,
            self.tr("Confirmation"),
            self.tr("Estimate number of tiles more then {}! Continue?").format(
                tiles_count_threshold
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )

        return reply == QMessageBox.StandardButton.Yes

    @pyqtSlot(str, int)
    def setProgressRange(self, message: str, value: int) -> None:
        """
        Sets the progress bar range and updates its message.

        :param message: A string containing the message to be displayed
                        on the progress bar.
        :param value: The total value indicating the range of progress.
        """
        self.progressBar.setFormat(message)
        self.progressBar.setRange(0, value)
        self.progressBar.setValue(0)

    @pyqtSlot()
    def updateProgress(self) -> None:
        """
        Updates the progress bar by incrementing its current value.
        """
        self.progressBar.setValue(self.progressBar.value() + 1)

    @pyqtSlot()
    def processInterrupted(self) -> None:
        """
        Restores the GUI state after the tile generation process is interrupted.
        """
        if self.work_thread is None:
            return
        self._stop_export()

        self.notifier.dismiss_all()
        self.notifier.display_message(
            self.tr("Tile generation was cancelled."),
            level=Qgis.MessageLevel.Warning,
        )

        self.restoreGui()

    @pyqtSlot()
    def processFinished(self) -> None:
        """
        Restores the GUI state and stops
        the tile generation process when it is completed.
        """
        work_thread = self.work_thread
        if work_thread is None:
            return
        warning = work_thread.warning
        project_source = (
            None
            if self._project_reset_pending
            else self._pending_project_source
        )

        self._finalize_processing()

        if self._web_publication is not None:
            self._submit_web_publication()
            return

        added_to_project = False
        if project_source is not None:
            layer = project_source.create_layer()
            added_to_project = (
                layer.isValid()
                and self._project.addMapLayer(layer) is not None
            )

        if isinstance(warning, TileGenerationWarning):
            self.notifier.dismiss_all()
            self.notifier.display_message(
                warning.user_message,
                level=Qgis.MessageLevel.Warning,
            )
        else:
            self.notifier.dismiss_all()
            self.notifier.display_message(
                self.tr(
                    "Tile generation completed successfully. The tileset was added to the project."
                )
                if added_to_project
                else self.tr("Tile generation completed successfully."),
                level=Qgis.MessageLevel.Success,
                widgets=self._create_output_actions(work_thread.output_path),
            )

        if project_source is not None and not added_to_project:
            self.notifier.display_message(
                self.tr(
                    "The tileset was exported but could not be added to the project."
                ),
                level=Qgis.MessageLevel.Warning,
                widgets=self._create_output_actions(work_thread.output_path),
            )
        self.restoreGui()

    def _discard_web_staging(self) -> None:
        if self._web_publication is not None:
            self._web_publication.staging.cleanup()
            self._web_publication = None

    def _submit_web_publication(self) -> None:
        publication = self._web_publication
        if publication is None:
            raise RuntimeError("No pending web publication")
        model = self._web_model()
        if model is None:
            self._discard_web_staging()
            self.restoreGui()
            return
        try:
            self._web_job, self._web_worker = connect.start_publication(
                model, publication
            )
        except connect.WebExportUnavailable as error:
            self._discard_web_staging()
            self._show_input_message("web", str(error))
            self.restoreGui()
            return
        except Exception as error:
            self._discard_web_staging()
            failure = TileGenerationError(
                user_message=self.tr(
                    "Could not start publication to NextGIS Web."
                )
            )
            failure.__cause__ = error
            self.notifier.display_exception(failure)
            self.restoreGui()
            return

        self._web_publication = None  # Connect worker now owns staging.
        self._web_cancel_requested = False
        self._web_worker.progress.connect(self._on_web_progress)
        self._web_job.statusChanged.connect(self._on_web_status)
        self._web_job.finished.connect(self._on_web_finished)
        self._web_job.destroyed.connect(self._on_web_job_destroyed)
        self._on_web_status(self.tr("Uploading tiles to NextGIS Web…"))
        self._update_export_status()
        self._update_grid_status()

    @pyqtSlot(str)
    def _on_web_status(self, status: str) -> None:
        if self._web_job is not None and not self._web_cancel_requested:
            self.progressBar.setFormat(status)
            self.progressBar.setRange(0, 100)
            self.progressBar.setValue(0)
            self.progressBar.setToolTip(status)

    @pyqtSlot(int)
    def _on_web_progress(self, progress: int) -> None:
        if self._web_job is not None and not self._web_cancel_requested:
            self.setProgressRange(self.tr("Uploading: %p%"), 100)
            self.progressBar.setValue(progress)

    def _cancel_web_publication(self) -> None:
        if self._web_job is not None and not self._web_cancel_requested:
            self._web_cancel_requested = True
            self._web_job.cancel()

    @pyqtSlot()
    def _on_web_job_destroyed(self) -> None:
        if self._web_job is not None:
            self._web_job = None
            self._web_worker = None
            self._show_input_message(
                "web",
                self.tr(
                    "NextGIS Connect stopped before publication finished."
                ),
            )
            self.restoreGui()

    @pyqtSlot()
    def _on_web_finished(self) -> None:
        if self._web_job is None:
            return
        self._web_job.destroyed.disconnect(self._on_web_job_destroyed)
        worker = self._web_worker
        self._web_job = None
        self._web_worker = None
        self.notifier.dismiss_all()
        if worker.tileset_url:
            message, level = self._publication_message(
                worker.mode, worker.publication_failed
            )
            widgets = self._publication_actions(
                worker.mode,
                worker.publication_url or worker.tileset_url,
                worker.service_url,
            )
            self.notifier.display_message(
                message, level=level, widgets=widgets
            )
            if (
                worker.project_resource_id is not None
                and not self._web_cancel_requested
                and not self._project_reset_pending
            ):
                # Let Connect finish updating its tree and release its job
                # before asking it to import the newly published resource.
                self._web_project_import = (
                    worker.project_target,
                    worker.project_resource_id,
                )
                self._web_project_import_timer.start(0)
        else:
            message = (
                self.tr("Publication was cancelled.")
                if self._web_cancel_requested
                else self.tr(
                    "Could not publish the tileset. See the messages from NextGIS Connect for details."
                )
            )
            self.notifier.display_message(
                message, level=Qgis.MessageLevel.Warning
            )
        self.restoreGui()

    def _publication_message(
        self, mode: ViewerMode, failed: bool
    ) -> Tuple[str, Qgis.MessageLevel]:
        if failed:
            message = {
                ViewerMode.WEBMAP: self.tr(
                    "The tileset was published, but the web map was not created."
                ),
                ViewerMode.WMS: self.tr(
                    "The tileset was published, but the WMS service was not created."
                ),
                ViewerMode.TMS: self.tr(
                    "The tileset was published, but the TMS URL is unavailable."
                ),
            }[mode]
            return message, Qgis.MessageLevel.Warning
        else:
            message = {
                ViewerMode.WEBMAP: self.tr(
                    "The tileset and web map were published."
                ),
                ViewerMode.WMS: self.tr(
                    "The tileset and WMS service were published."
                ),
                ViewerMode.TMS: self.tr(
                    "The tileset was published. Its TMS (XYZ) URL is ready to copy."
                ),
            }.get(
                mode,
                self.tr("The tileset was published to NextGIS Web."),
            )
            return message, Qgis.MessageLevel.Success

    def _publication_actions(
        self,
        mode: ViewerMode,
        publication_url: str,
        service_url: Optional[str],
    ) -> List[QWidget]:
        button = QPushButton(
            self.tr("Open preview")
            if mode in (ViewerMode.TMS, ViewerMode.WMS)
            else self.tr("Open in browser")
        )
        button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(publication_url))
        )
        widgets: List[QWidget] = [button]
        if service_url:
            copy_button = QPushButton(
                self.tr("Copy WMS URL")
                if mode is ViewerMode.WMS
                else self.tr("Copy TMS URL")
            )
            copy_button.setToolTip(service_url)
            copy_button.clicked.connect(
                lambda: QApplication.clipboard().setText(service_url)
            )
            widgets.append(copy_button)
        return widgets

    @pyqtSlot()
    def _import_web_resource(self) -> None:
        request = self._web_project_import
        self._web_project_import = None
        if request is None:
            return
        status = connect.connection_status()
        if status.model is None:
            self._show_input_message("web", status.message)
            return
        try:
            connect.add_resource_to_project(status.model, *request)
        except Exception as error:
            logger.warning(
                "Could not hand the published resource to NextGIS Connect: %s",
                type(error).__name__,
            )
            self.notifier.display_message(
                self.tr(
                    "The resource was published but could not be added to the project through NextGIS Connect."
                ),
                level=Qgis.MessageLevel.Warning,
            )

    @pyqtSlot()
    def processError(self) -> None:
        """
        Restores the GUI state and reports a tile generation error.
        """
        work_thread = self.work_thread

        if work_thread is None:
            return
        self._stop_export()
        self.restoreGui()

        if work_thread.error is None:
            return

        self.notifier.dismiss_all()
        self.notifier.display_exception(work_thread.error)

    def _stop_export(self) -> None:
        self._cancel_web_publication()
        if self.work_thread is not None and self.work_thread.isRunning():
            self.work_thread.request_stop()
        self._finalize_processing()
        self._discard_web_staging()

    def _finalize_processing(self) -> None:
        worker = self.work_thread
        if worker is None:
            return

        worker.wait()
        worker.finish_processing()
        self.work_thread = None
        self._pending_project_source = None

    def restoreGui(self) -> None:
        """
        Restores the initial GUI state
        after a process has finished or been interrupted.
        """
        self.progressBar.setFormat("%p%")
        self.progressBar.setToolTip("")
        self.progressBar.setRange(0, 1)
        self.progressBar.setValue(0)
        self._update_export_status()

        self.button_run.setText(self.tr("Create tileset"))
        self._sync_project_state()

    def _update_export_status(
        self, _item: Optional[QgsMessageBarItem] = None
    ) -> None:
        running = self.work_thread is not None or self._web_job is not None
        has_message = self.message_bar.currentItem() is not None
        self.export_estimate_groupbox.setVisible(
            not running and not has_message
        )
        self.progressBar.setVisible(running)
        self.message_bar.setVisible(not running and has_message)

    def reject(self) -> None:
        """
        Handle dialog close requests.

        :param event: Qt close event instance.
        """
        if self._web_job is not None:
            reply = QMessageBox.question(
                self,
                self.tr("Publication in progress"),
                self.tr("Cancel publication and close the dialog?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                super().reject()
            return
        if self.work_thread is None or not self.work_thread.isRunning():
            super().reject()
            return

        reply = QMessageBox.question(
            self,
            self.tr("Tile generation in progress"),
            self.tr(
                "Tile generation is still running.\n"
                "Do you want to cancel it and close the dialog?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        super().reject()

    def __on_output_format_changed(self, index: int) -> None:
        """
        Update UI state according to selected tiles writer mode.
        """
        writer_mode: Optional[TilesWriterMode] = (
            self.output_format_combo_box.itemData(index)
        )

        self._apply_output_mode(writer_mode)
        if writer_mode is TilesWriterMode.WEB:
            self._web_model()
        self._update_grid_status()

    def _apply_output_mode(
        self,
        writer_mode: Optional[TilesWriterMode],
    ) -> None:
        settings = (
            self._settings
            if writer_mode is not None and self._writer_mode is None
            else None
        )
        if writer_mode is None:
            self.tile_size_combo_box.clear()
            self.tile_size_combo_box.setEnabled(False)
            self.cmbFormat.clear()
            self.cmbFormat.setEnabled(False)
        elif settings is not None:
            image_index = settings.tile_output_format
            image_format = (
                TILE_IMAGE_FORMATS[image_index]
                if 0 <= image_index < len(TILE_IMAGE_FORMATS)
                else None
            )
            self._populate_tile_options(
                writer_mode, settings.tile_size, image_format
            )
            self.transparent_background_checkbox.setChecked(
                self.cmbFormat.currentData() == "png"
                and settings.transparent_background
            )
        else:
            self._populate_tile_options(writer_mode)
        self._configure_output_path(writer_mode)
        self._populate_viewer_combo_box(writer_mode)
        self._update_viewer_controls()
        self._update_add_to_project(writer_mode)

        for checkbox, supported, preference in (
            (
                self.chkWriteOverview,
                writer_mode
                not in (None, TilesWriterMode.NGM, TilesWriterMode.WEB),
                "write_overview",
            ),
            (
                self.chkWriteJson,
                writer_mode
                not in (None, TilesWriterMode.NGM, TilesWriterMode.WEB),
                "write_json_metadata",
            ),
            (
                self.chkWriteMapurl,
                writer_mode is TilesWriterMode.DIR,
                "write_mapurl",
            ),
            (
                self.chkMBTilesCompression,
                writer_mode is TilesWriterMode.MBTILES,
                "use_mbtiles_compression",
            ),
        ):
            checkbox.setEnabled(supported)
            if not supported:
                checkbox.setChecked(False)
            elif settings is not None:
                checkbox.setChecked(getattr(settings, preference))

        supports_tms = writer_mode in (
            TilesWriterMode.DIR,
            TilesWriterMode.ZIP,
        )
        self.chkTMSConvention.setEnabled(supports_tms)
        self.chkTMSConvention.setChecked(
            writer_mode is TilesWriterMode.MBTILES
            or (
                supports_tms
                and settings is not None
                and settings.use_tms_convention
            )
        )

    def _set_zoom_from_map(self, lower: bool) -> None:
        self.grid_renderer.update_map_zoom_estimate()
        self._update_grid_status()
        zoom = self.grid_renderer.map_zoom
        if zoom is None:
            return
        zoom = max(0, min(MAX_SELECTABLE_ZOOM, zoom))
        if lower:
            self.zoom_range_slider.setLowerValue(zoom)
        else:
            self.zoom_range_slider.setUpperValue(zoom)

    def _zoom_map(self, zoom: int) -> None:
        try:
            self.grid_renderer.zoom_map_to(zoom)
        except (QgsCsException, ValueError, OverflowError):
            pass
        self._update_grid_status()

    def __is_input_parameters_valid(self) -> bool:
        """
        Validate user-provided input parameters before starting tile generation.

        :return: ``True`` if all input parameters are valid, ``False`` otherwise.
        """
        if not any(
            layer.isValid() for layer in self.grid_renderer.source_layers()
        ):
            self._show_input_message(
                "layers",
                self.tr(
                    "No visible layers to export. Add or enable a map layer."
                ),
            )
            return False

        if not self.extent_widget.isValid():
            self._show_input_message(
                "extent",
                self.tr("Please specify a valid map extent."),
            )
            return False

        min_zoom = self.zoom_range_slider.lowerValue()
        max_zoom = self.zoom_range_slider.upperValue()
        if min_zoom > max_zoom:
            self._show_input_message(
                "zoom",
                self.tr(
                    "Maximum zoom value is lower than minimum. Please correct this and try again."
                ),
            )
            return False

        return True

    def __save_settings(self) -> None:
        """
        Persist current dialog state to plugin settings.
        """
        settings = self._settings

        if self._writer_mode is not TilesWriterMode.WEB:
            path = Path(self.output_path_file_widget.filePath())
            settings.last_output_dir = str(
                path
                if self._writer_mode is TilesWriterMode.DIR
                else path.parent
            )

        settings.min_zoom = self.zoom_range_slider.lowerValue()
        settings.max_zoom = self.zoom_range_slider.upperValue()
        settings.tile_size = self.tile_size_combo_box.currentData()
        settings.dpi = self.spinbox_dpi.value()
        settings.metatile_size = self.metatile_size_spin_box.value()
        settings.prefer_processing = (
            self.prefer_processing_checkbox.isChecked()
        )
        settings.tile_output_format = TILE_IMAGE_FORMATS.index(
            self.cmbFormat.currentData()
        )
        settings.jpg_quality = self.spnQuality.value()
        settings.enable_antialiasing = self.chkAntialiasing.isChecked()
        settings.transparent_background = (
            self.transparent_background_checkbox.isChecked()
        )
        settings.render_outside_tiles = self.chkRenderOutsideTiles.isChecked()
        settings.clip_to_extent = self.clip_to_extent_checkbox.isChecked()
        if self._writer_mode is not TilesWriterMode.WEB:
            settings.use_tms_convention = self.chkTMSConvention.isChecked()
            settings.use_mbtiles_compression = (
                self.chkMBTilesCompression.isChecked()
            )
            settings.write_json_metadata = self.chkWriteJson.isChecked()
            settings.write_overview = self.chkWriteOverview.isChecked()
            settings.write_mapurl = self.chkWriteMapurl.isChecked()
        if self._writer_mode is TilesWriterMode.DIR:
            settings.viewer_mode = self.viewer_combo_box.currentData()
            settings.viewer_controls = self._viewer_controls()
        if self._writer_mode is TilesWriterMode.WEB:
            settings.web_publication = self._web_publication_mode
        settings.add_to_project = self._add_to_project_preference

    def __validate_osm_restriction(
        self, layers: List[QgsMapLayer], tiles_count: int
    ) -> Optional[List[QgsMapLayer]]:
        """
        Validates OSM tile usage restrictions and optionally filters out
        prohibited layers after user confirmation.

        :param layers: List of canvas layers.
        :param tiles_count: Final number of tiles to be generated.
        :returns:
            - Updated list of layers if generation can continue.
            - None if the user cancels or all OSM layers must be skipped.
        """
        osm_restriction = OpenStreetMapRestriction()
        is_violated, message, skipped_layers = (
            osm_restriction.validate_restriction(layers, tiles_count)
        )

        if not is_violated:
            return layers

        if len(skipped_layers) == len(layers):
            self.notifier.dismiss_all()
            self.notifier.display_message(
                message,
                level=Qgis.MessageLevel.Warning,
            )
            return None

        reply = QMessageBox.question(
            self,
            self.tr("OpenStreetMap Layer Restriction"),
            message
            + "<br><br>"
            + self.tr(
                "Are you sure you want to continue without OpenStreetMap layers?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply == QMessageBox.StandardButton.No:
            return None

        return [layer for layer in layers if layer not in skipped_layers]

    def _confirm_overwrite(self, output_path: Path, description: str) -> bool:
        if not output_path.exists():
            return True

        message = self.tr(
            "The {desc} already exists and will be overwritten:\n"
            "{path}\n\n"
            "Are you sure you want to continue?"
        ).format(desc=description, path=str(output_path))

        reply = QMessageBox.question(
            self,
            self.tr("Output path exists"),
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        return reply == QMessageBox.StandardButton.Yes

    def _tileset_name_error(self, tileset_name: str) -> str:
        if not tileset_name.strip():
            return self.tr(
                "Tileset name cannot be empty. Please specify a name."
            )
        if tileset_name in {".", ".."} or UNSAFE_NAME_PATTERN.search(
            tileset_name
        ):
            return self.tr(
                "Tileset name contains forbidden characters or reserved names. "
                "Please choose a different name."
            )
        return ""

    def __is_tileset_name_valid(self, tileset_name: str) -> bool:
        error = self._tileset_name_error(tileset_name)
        if error:
            self._show_input_message("name", error)
            return False
        return True

    def _on_tileset_name_changed(self, name: str) -> None:
        if "name" not in self._input_messages:
            return
        if not self._tileset_name_error(name):
            self._dismiss_input_message("name")

    def _start_extent_replacement(self) -> None:
        self._replacing_extent = True
        self._update_grid_parameters()

    def _finish_extent_replacement(self) -> None:
        if self._replacing_extent:
            self._replacing_extent = False
            self._update_grid_parameters()

    @pyqtSlot(bool)
    def __on_extent_toggle_dialog_visibility(self, visible: bool) -> None:
        """
        Shows or hides the dialog while the user is interactively
        defining an extent on the map canvas.

        This slot is connected to :py:signal:`QgsExtentWidget.toggleDialogVisibility`
        and is triggered when the extent widget enters or leaves the
        "Select extent on map" interaction mode.

        :param visible: Whether the dialog should be visible.
        :type visible: bool
        """
        self._drawing_extent = not visible
        self._update_extent_editor()
        if visible:
            self.show()
            self.raise_()
            self.activateWindow()
        else:
            self.hide()

    def _populate_output_format_combo_box(self) -> None:
        """
        Populate the output format combo box with supported tiles writer modes.
        """
        self.output_format_combo_box.clear()

        writer_modes: Dict[TilesWriterMode, str] = {
            TilesWriterMode.DIR: self.tr("Directory"),
            TilesWriterMode.ZIP: self.tr("ZIP archive"),
            TilesWriterMode.MBTILES: self.tr("MBTiles"),
            TilesWriterMode.PMTILES: self.tr("PMTiles"),
            TilesWriterMode.NGM: self.tr("NextGIS Mobile"),
            TilesWriterMode.WEB: "NextGIS Web",
        }

        for writer_mode, label in writer_modes.items():
            self._add_output_format_item(writer_mode, label)

    def _populate_viewer_combo_box(
        self, output: Optional[TilesWriterMode]
    ) -> None:
        combo = self.viewer_combo_box
        with QSignalBlocker(combo):
            combo.clear()
            combo.addItem(self.tr("None"), ViewerMode.NONE)
            if output is TilesWriterMode.WEB:
                combo.addItem(self.tr("Web map"), ViewerMode.WEBMAP)
                combo.addItem(self.tr("TMS service"), ViewerMode.TMS)
                combo.addItem(self.tr("WMS service"), ViewerMode.WMS)
                mode = self._web_publication_mode
            elif output is TilesWriterMode.DIR:
                combo.addItem("Leaflet", ViewerMode.LEAFLET)
                combo.addItem("OpenLayers", ViewerMode.OPENLAYERS)
                mode = self._local_viewer
            else:
                mode = ViewerMode.NONE
            combo.setCurrentIndex(max(0, combo.findData(mode)))

    def _remember_publication(self) -> None:
        mode = self.viewer_combo_box.currentData()
        if self._writer_mode is TilesWriterMode.WEB:
            if isinstance(mode, ViewerMode):
                self._web_publication_mode = mode
                self._update_add_to_project(TilesWriterMode.WEB)
                self._update_grid_status()
        elif self._writer_mode is TilesWriterMode.DIR and isinstance(
            mode, ViewerMode
        ):
            self._local_viewer = mode

    def _viewer_controls(self) -> ViewerControls:
        return ViewerControls(
            **{
                name: getattr(self, f"viewer_{name}").isChecked()
                for name in vars(ViewerControls())
            }
        )

    def _update_viewer_controls(self) -> None:
        directory = self._writer_mode is TilesWriterMode.DIR
        web = self._writer_mode is TilesWriterMode.WEB
        self.viewer_label.setText(
            self.tr("Also create") if web else self.tr("Engine")
        )
        self.viewer_combo_box.setToolTip(
            self.tr(
                "Create a web map or WMS service, or get the tileset's TMS URL."
            )
            if web
            else self.tr("Create an HTML map for tiles saved to a folder.")
        )
        self.viewer_label.setEnabled(directory or web)
        self.viewer_combo_box.setEnabled(directory or web)
        self.viewer_controls_group.setVisible(not web)
        self.viewer_controls_group.setEnabled(
            directory
            and self.viewer_combo_box.currentData()
            in (ViewerMode.LEAFLET, ViewerMode.OPENLAYERS)
        )

    def _remember_add_to_project(self, checked: bool) -> None:
        if self._can_add_to_project:
            self._add_to_project_preference = checked

    def _update_add_to_project(
        self, writer_mode: Optional[TilesWriterMode]
    ) -> None:
        if writer_mode is None:
            self._can_add_to_project = False
            tooltip = ""
        elif writer_mode is TilesWriterMode.WEB:
            self._can_add_to_project = True
            tooltip = (
                self.tr(
                    "Add the published service to the project through NextGIS Connect."
                )
                if self._web_publication_mode is ViewerMode.WMS
                else self.tr(
                    "Add the published tileset to the project as an XYZ layer through NextGIS Connect."
                )
            )
        else:
            self._can_add_to_project = (
                project_tileset_provider(writer_mode) is not None
            )
            if self._can_add_to_project:
                tooltip = self.tr(
                    "Add the tileset to the project as a raster layer."
                )
            elif writer_mode is TilesWriterMode.ZIP:
                tooltip = self.tr(
                    "Extract the ZIP before loading its tiles as an XYZ layer."
                )
            else:
                tooltip = self.tr(
                    "QGIS cannot add this format as a raster layer."
                )
        self.add_to_project_checkbox.setToolTip(tooltip)
        self._sync_add_to_project()

    def _sync_add_to_project(self) -> None:
        with QSignalBlocker(self.add_to_project_checkbox):
            self.add_to_project_checkbox.setChecked(
                self._can_add_to_project and self._add_to_project_preference
            )

    def _add_output_format_item(
        self,
        writer_mode: TilesWriterMode,
        label: str,
    ) -> None:
        """
        Add a single output format item to the combo box
        with optional per-mode customization.
        """
        combo_box = self.output_format_combo_box
        combo_box.addItem(label, writer_mode)

        if writer_mode is TilesWriterMode.NGM:
            index: int = combo_box.count() - 1

            combo_box.setItemIcon(index, self._mobile_format_icon)
            combo_box.setItemData(
                index,
                self.tr("NextGIS Mobile archive (.ngrc)"),
                Qt.ItemDataRole.ToolTipRole,
            )
        elif writer_mode is TilesWriterMode.WEB:
            combo_box.setItemIcon(
                combo_box.count() - 1,
                QIcon(":/plugins/qtiles/icons/ngw_logo.svg"),
            )

    def _populate_tile_options(
        self,
        writer_mode: TilesWriterMode,
        size: Optional[int] = None,
        image_format: Optional[str] = None,
    ) -> None:
        profile = writer_mode.tile_profile
        self.tile_size_combo_box.clear()
        for allowed_size in profile.sizes:
            self.tile_size_combo_box.addItem(
                f"{allowed_size} px", allowed_size
            )
        self.tile_size_combo_box.setCurrentIndex(
            self.tile_size_combo_box.findData(
                size if size in profile.sizes else profile.default_size
            )
        )
        self.tile_size_combo_box.setEnabled(len(profile.sizes) > 1)

        with QSignalBlocker(self.cmbFormat):
            self.cmbFormat.clear()
            for allowed_format in profile.image_formats:
                self.cmbFormat.addItem(allowed_format.upper(), allowed_format)
            self.cmbFormat.setCurrentIndex(
                self.cmbFormat.findData(
                    image_format
                    if image_format in profile.image_formats
                    else profile.image_formats[0]
                )
            )
            self.cmbFormat.setEnabled(len(profile.image_formats) > 1)
        self._on_tile_image_format_changed()

    def _update_output_path_suggestion(self) -> None:
        writer_mode = self._writer_mode
        if writer_mode in (None, TilesWriterMode.WEB):
            return
        directory = Path(self._settings.last_output_dir)
        name = self.leRootDir.text().strip(" .")
        if (
            writer_mode.is_directory
            or not name
            or UNSAFE_NAME_PATTERN.search(name)
        ):
            suggestion = directory
        else:
            suggestion = directory / f"{name}{writer_mode.file_extension}"
        self.output_path_file_widget.setDefaultRoot(str(suggestion))

    def _configure_output_path(
        self, writer_mode: Optional[TilesWriterMode]
    ) -> None:
        previous_mode = self._writer_mode
        self._writer_mode = writer_mode
        web = writer_mode is TilesWriterMode.WEB
        self.label_11.setVisible(not web)
        self.output_path_file_widget.setVisible(not web)
        self.web_destination_widget.setVisible(web)
        if web:
            self._dismiss_input_message("path")
            return
        self._dismiss_input_message("web")
        self._dismiss_input_message("web_group")
        if writer_mode is None:
            self._dismiss_input_message("path")
            self.output_path_file_widget.lineEdit().setPlaceholderText("")
            return
        if previous_mode in (None, TilesWriterMode.WEB):
            previous_mode = self._previous_local_writer_mode
        self._previous_local_writer_mode = writer_mode
        self.output_path_file_widget.lineEdit().setPlaceholderText(
            self.tr("Choose a folder")
            if writer_mode.is_directory
            else self.tr("Choose a file")
        )
        if writer_mode.is_directory:
            self.output_path_file_widget.setStorageMode(
                QgsFileWidget.StorageMode.GetDirectory
            )
            self.output_path_file_widget.setFilter("")
        else:
            self.output_path_file_widget.setStorageMode(
                QgsFileWidget.StorageMode.SaveFile
            )
            self.output_path_file_widget.setFilter(
                file_dialog_filter(writer_mode)
            )

        self._update_output_path_suggestion()
        current_path_str = self.output_path_file_widget.filePath()
        if not current_path_str or previous_mode is None:
            return

        current_path = Path(current_path_str)
        if writer_mode.is_directory and previous_mode.is_directory:
            new_path = current_path
        elif writer_mode.is_directory:
            new_path = current_path.parent
        elif previous_mode.is_directory:
            name = self.leRootDir.text().strip(" .")
            if not name or UNSAFE_NAME_PATTERN.search(name):
                name = self._suggest_tileset_name()
            new_path = current_path / f"{name}{writer_mode.file_extension}"
        else:
            new_path = current_path.with_suffix(writer_mode.file_extension)
        self.output_path_file_widget.setFilePath(str(new_path))

    def _on_output_path_changed(self, path: str) -> None:
        if path:
            self._dismiss_input_message("path")
        if self._writer_mode is not TilesWriterMode.DIR or not path:
            return
        # QFileDialog supplies native separators; keep the path consistent.
        separators = ("/", "\\") if os.name == "nt" else ("/",)
        if not path.endswith(separators):
            with QSignalBlocker(self.output_path_file_widget):
                self.output_path_file_widget.setFilePath(path + os.sep)

    def _create_output_actions(self, output_path: Path) -> List[QWidget]:
        """
        Build action buttons for a successfully generated tileset.
        """
        open_button = QPushButton(self.tr("Show in File Manager"))
        open_button.pressed.connect(
            lambda: self._open_output_in_file_manager(output_path)
        )

        return [open_button]

    def _open_output_in_file_manager(self, output_path: Path) -> None:
        """
        Reveal the generated tileset in the system file manager.
        """
        if not output_path.exists():
            self.notifier.display_message(
                self.tr("Generated output could not be found."),
                level=Qgis.MessageLevel.Warning,
            )
            return

        try:
            reveal_in_file_manager(output_path)
        except Exception as cause:
            error = QTilesError(
                log_message="Failed to open output in file manager.",
                user_message=self.tr(
                    "Failed to open output in file manager. Please try to locate it manually at:\n{path}"
                ).format(path=str(output_path)),
            )
            error.__cause__ = cause
            self.notifier.display_exception(error)
