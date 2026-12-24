def reload_plugin(iface, expected_path, output):
    import logging
    from pathlib import Path

    from qgis import utils
    from qgis.PyQt.QtCore import QCoreApplication, QEvent, QFile
    from qgis.PyQt.QtGui import QIcon
    from qgis.PyQt.QtWidgets import (
        QApplication,
        QListWidget,
        QTextBrowser,
        QToolBar,
    )

    def toolbars():
        return iface.mainWindow().findChildren(QToolBar, "QTilesToolbar")

    logger = logging.getLogger("qtiles")
    handlers = logger.handlers.copy()
    assert not toolbars()
    for viewer in ("leaflet", "openlayers"):
        assert utils.loadPlugin("qtiles")
        assert utils.startPlugin("qtiles")
        try:
            plugin = utils.plugins["qtiles"]
            import qtiles

            assert (
                Path(qtiles.__file__).resolve().parent
                == Path(expected_path).resolve()
            )
            assert plugin.is_ready
            plugin.initGui()
            (toolbar,) = toolbars()
            (action,) = toolbar.actions()
            assert not action.icon().isNull()
            action.trigger()
            (dialog,) = [
                widget
                for widget in QApplication.topLevelWidgets()
                if widget.objectName() == "qtiles_main_window"
                and widget.isVisible()
            ]
            extent = dialog.show_extent_button.icon()
            for size in (16, 48):
                off = extent.pixmap(
                    size, size, QIcon.Mode.Normal, QIcon.State.Off
                )
                on = extent.pixmap(
                    size, size, QIcon.Mode.Normal, QIcon.State.On
                )
                assert not off.isNull() and not on.isNull()
                assert off.toImage() != on.toImage()
            zoom = dialog.zoom_widget
            assert (
                not zoom.lower_button.icon()
                .pixmap(32, 32, QIcon.Mode.Disabled)
                .isNull()
            )
            from qtiles.features.export.writers.enums import ViewerMode
            from qtiles.features.export.writers.utils import copy_viewer_assets
            from qtiles.ui_kit.components import AboutDialog

            copy_viewer_assets(Path(output) / viewer, ViewerMode(viewer))
            about = AboutDialog(
                "qtiles",
                components_path=Path(expected_path)
                / "assets/components/index.json",
            )
            try:
                html = about.findChild(
                    QTextBrowser, "about_text_browser"
                ).toHtml()
                assert (
                    about.findChild(
                        QListWidget, "components_list_widget"
                    ).count()
                    == 5
                )
                assert "docs.nextgis." in html
                assert "youtube.com" in html
            finally:
                about.deleteLater()
        finally:
            assert utils.unloadPlugin("qtiles")
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not toolbars()
        assert not QFile.exists(":/plugins/qtiles/icons/qtiles.svg")
        assert logger.handlers == handlers


def unload_during_export(iface, output):
    from pathlib import Path
    from unittest.mock import Mock, patch

    from qgis import utils
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    from qgis.PyQt.QtWidgets import QApplication, QMessageBox, QToolBar

    for state in ("finished", "interrupted", "publishing"):
        assert utils.loadPlugin("qtiles")
        assert utils.startPlugin("qtiles")
        try:
            from qtiles.features.export.writers.enums import TilesWriterMode

            toolbar = iface.mainWindow().findChild(QToolBar, "QTilesToolbar")
            toolbar.actions()[0].trigger()
            (dialog,) = [
                widget
                for widget in QApplication.topLevelWidgets()
                if widget.objectName() == "qtiles_main_window"
                and widget.isVisible()
            ]
            job = Mock()
            if state == "publishing":
                dialog._web_job = job
            else:
                target = Path(output) / (state + ".zip")
                target.write_bytes(b"output")
                dialog.output_format_combo_box.setCurrentIndex(
                    dialog.output_format_combo_box.findData(
                        TilesWriterMode.ZIP
                    )
                )
                dialog.output_path_file_widget.setFilePath(str(target))
                job.isRunning.return_value = False
                job.interrupted = state == "interrupted"
                job.error = None
                job.writer_mode = TilesWriterMode.ZIP
                job.output_path = target
                dialog.work_thread = job
        finally:
            with patch.object(
                QMessageBox,
                "question",
                return_value=QMessageBox.StandardButton.No,
            ) as question:
                assert utils.unloadPlugin("qtiles")
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        question.assert_not_called()
        if state == "publishing":
            job.cancel.assert_called_once_with()
        else:
            job.finish_processing.assert_called_once_with()
            assert target.exists() == (state == "finished")


def failed_startup(iface):
    import logging
    import sys
    from unittest.mock import patch

    from qgis import utils
    from qgis.core import Qgis, QgsSettings
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    from qgis.PyQt.QtWidgets import QPushButton, QToolBar

    bar = iface.messageBar()
    baseline = list(bar.items())
    logger = logging.getLogger("qtiles")
    handlers = logger.handlers.copy()
    failure_key = "NextGIS/QTiles/other/didLastLaunchFail"
    for module, restart in (
        ("qtiles.plugin.plugin_factory", False),
        ("qtiles.plugin.desktop", True),
        ("qtiles.plugin.desktop", False),
    ):
        assert utils.loadPlugin("qtiles")
        with patch.dict(sys.modules, {module: None}):
            assert utils.startPlugin("qtiles")
            try:
                plugin = utils.plugins["qtiles"]
                if module == "qtiles.plugin.desktop":
                    assert not plugin.is_ready
                    assert QgsSettings().value(failure_key, type=bool)
                plugin.initGui()
                (notice,) = [
                    item for item in bar.items() if item not in baseline
                ]
                assert notice.level() == Qgis.MessageLevel.Critical
                assert notice.duration() == 0
                assert (module not in notice.text()) == restart
                assert len(notice.findChildren(QPushButton)) >= 2
                assert not iface.mainWindow().findChildren(
                    QToolBar, "QTilesToolbar"
                )
            finally:
                assert utils.unloadPlugin("qtiles")
                QCoreApplication.sendPostedEvents(
                    None, QEvent.Type.DeferredDelete
                )
        assert list(bar.items()) == baseline
        assert logger.handlers == handlers

    assert utils.loadPlugin("qtiles")
    assert utils.startPlugin("qtiles")
    try:
        assert iface.mainWindow().findChild(QToolBar, "QTilesToolbar")
        assert not QgsSettings().value(failure_key, type=bool)
    finally:
        assert utils.unloadPlugin("qtiles")


def partial_startup(iface):
    from unittest.mock import patch

    from qgis import utils
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    from qgis.PyQt.QtWidgets import QToolBar

    raster = iface.rasterMenu()
    help_menu = iface.pluginHelpMenu()
    before = raster.actions(), help_menu.actions()
    assert utils.loadPlugin("qtiles")
    from qtiles.plugin.desktop import QTilesDesktop

    start = QTilesDesktop.start

    def fail_after_registration(desktop, lifetime):
        start(desktop, lifetime)
        assert iface.mainWindow().findChild(QToolBar, "QTilesToolbar")
        raise RuntimeError("Registration interrupted")

    with patch.object(QTilesDesktop, "start", fail_after_registration):
        assert utils.startPlugin("qtiles")
    try:
        assert not utils.plugins["qtiles"].is_ready
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not iface.mainWindow().findChildren(QToolBar, "QTilesToolbar")
        assert (raster.actions(), help_menu.actions()) == before
        assert (
            iface.messageBar().currentItem().text()
            == "Registration interrupted"
        )
    finally:
        assert utils.unloadPlugin("qtiles")
