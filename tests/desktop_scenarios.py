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
            from qtiles.features.export.domain.formats import ViewerMode
            from qtiles.features.export.infrastructure.writers.utils import (
                copy_viewer_assets,
            )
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


def sandbox_publication(iface, group_id=None, name=None):
    from time import monotonic
    from uuid import uuid4

    from qgis import utils
    from qgis.PyQt.QtCore import QModelIndex
    from qgis.PyQt.QtTest import QTest
    from qgis.PyQt.QtWidgets import QApplication

    clipboard = QApplication.clipboard()
    if (
        clipboard.mimeData() is None
        and QApplication.platformName() == "offscreen"
    ):
        clipboard.setText("")

    def wait(predicate, description):
        deadline = monotonic() + 60
        while not predicate():
            assert monotonic() < deadline, (description, errors, stages)
            QTest.qWait(20)

    for package in ("nextgis_connect", "qtiles"):
        assert utils.loadPlugin(package), package
        assert utils.startPlugin(package), package

    from nextgis_connect.legacy.ngw.qgis.qgis_ngw_connection import (
        NgwConnection,
        NgwConnectionsManager,
        QgsNgwConnection,
    )

    from qtiles.features.export.infrastructure import connect

    server = "https://sandbox.nextgis.com"
    connection = NgwConnection(str(uuid4()), "Sandbox", server, None)
    manager = NgwConnectionsManager()
    manager.upsert(connection)
    manager.save()
    model = utils.plugins["nextgis_connect"].resource_model
    errors = []
    stages = []
    model.errorOccurred.connect(lambda *args: errors.append(str(args[2])))
    model.resetModel(QgsNgwConnection(connection))
    status = connect.connection_status()
    assert status.model is model, (status.message, errors)
    root = QModelIndex()
    if model.canFetchMore(root):
        model.fetchMore(root)
    wait(lambda: not model.jobs, "root")
    assert model.rowCount() == 1, errors
    from tempfile import TemporaryDirectory

    import requests
    from qgis.core import QgsProject
    from qgis.PyQt.QtCore import QPersistentModelIndex
    from qgis.PyQt.QtGui import QColor, QImage

    from qtiles.features.export.domain.formats import ViewerMode
    from qtiles.features.export.infrastructure.writers.zip_tiles_writer import (
        ZipTilesWriter,
    )
    from qtiles.features.tile_grid.domain.tile import Tile

    parent = model.index(0, 0)
    if model.canFetchMore(parent):
        model.fetchMore(parent)
    wait(lambda: not model.jobs, "children")
    assert model.rowCount(parent) > 0, errors
    if group_id is None:
        return
    index = model.index_from_id(group_id)
    assert index and index.isValid(), errors
    target = connect.WebTarget(
        QPersistentModelIndex(index), model.connection_id
    )
    staging = TemporaryDirectory()
    with staging:
        publication = connect.WebPublication(
            target, name, (-180, -85, 180, 85), ViewerMode.WMS, staging
        )
        writer = ZipTilesWriter(output_path=publication.archive, root_dir=name)
        color = QColor("#176fc1")
        image = QImage(256, 256, QImage.Format.Format_RGB32)
        image.fill(color)
        writer.write_tile(Tile(0, 0, 0), image, "PNG", -1)
        writer.finalize()
        job, worker = connect.start_publication(model, publication)
        job.statusChanged.connect(stages.append)
        job.finished.connect(lambda: stages.append("finished"))
        wait(lambda: "finished" in stages or errors, "publication")
        assert not errors, (errors, stages)
        assert worker.tileset_url and worker.service_url, errors
        tileset_id = int(worker.tileset_url.rstrip("/").split("/")[-1])
        assert worker.service_url.startswith(server + "/")
        from nextgis_connect.legacy.ngw.core.ngw_webmap import (
            NGWWebMap,
            NGWWebMapLayer,
        )

        layer = NGWWebMapLayer(
            tileset_id, name, is_visible=True, transparency=None, legend=None
        )
        webmap = NGWWebMap.create_in_group(
            name + " — Web map",
            connect.group_from_index(index),
            [layer.toDict()],
            bbox=publication.bounds,
        )
        assert webmap.resource_id > 0
        for url in (
            f"{server}/api/component/render/tile?resource={tileset_id}&z=0&x=0&y=0",
            worker.service_url
            + f"?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap&LAYERS=ngw_id_{tileset_id}&STYLES=&SRS=EPSG:3857&BBOX=-20037508,-20037508,20037508,20037508&WIDTH=256&HEIGHT=256&FORMAT=image/png",
        ):
            reply = requests.get(url, timeout=15)
            reply.raise_for_status()
            result = QImage.fromData(reply.content)
            assert (
                result.width() == result.height() == 256
                and result.pixelColor(128, 128) == color
            ), url
        project = QgsProject.instance()
        try:
            connect.add_resource_to_project(model, target, tileset_id)
            wait(
                lambda: any(
                    layer.isValid() and layer.name() == name
                    for layer in project.mapLayers().values()
                ),
                "import",
            )
        finally:
            project.clear()
            assert not project.isDirty()


def connect_availability(iface):
    from types import SimpleNamespace
    from unittest.mock import patch

    from qgis import utils
    from qgis.core import QgsProject, QgsVectorLayer
    from qgis.PyQt.QtWidgets import QApplication, QLabel, QToolBar

    project = QgsProject.instance()
    project.addMapLayer(
        QgsVectorLayer("Point?crs=EPSG:4326", "Source", "memory")
    )
    assert utils.loadPlugin("qtiles")
    assert utils.startPlugin("qtiles")
    try:
        from qtiles.features.export.domain.formats import TilesWriterMode
        from qtiles.features.export.infrastructure import connect

        toolbar = iface.mainWindow().findChild(QToolBar, "QTilesToolbar")
        toolbar.actions()[0].trigger()
        dialog = next(
            w
            for w in QApplication.topLevelWidgets()
            if w.objectName() == "qtiles_main_window" and w.isVisible()
        )
        QApplication.processEvents()
        combo = dialog.output_format_combo_box
        web = combo.findData(TilesWriterMode.WEB)
        local = combo.findData(TilesWriterMode.DIR)
        assert web >= 0 and local >= 0
        registry = SimpleNamespace(
            available_plugins=[], isPluginLoaded=lambda name: False
        )
        with patch.object(connect, "utils", registry):
            from qtiles.features.export.domain.formats import ViewerMode

            registry.pluginMetadata = lambda name, key: "__error__"
            combo.setCurrentIndex(web)
            publication = dialog.viewer_combo_box
            for mode in (
                ViewerMode.NONE,
                ViewerMode.WEBMAP,
                ViewerMode.TMS,
                ViewerMode.WMS,
            ):
                publication.setCurrentIndex(publication.findData(mode))
                assert publication.currentData() == mode
                assert dialog.add_to_project_checkbox.isEnabled(), mode
                assert ("XYZ" in dialog.add_to_project_checkbox.toolTip()) == (
                    mode is not ViewerMode.WMS
                )
            combo.setCurrentIndex(local)
            for version in ("__error__", "4.2.4", "5.0.0"):
                registry.pluginMetadata = lambda name, key: version
                combo.setCurrentIndex(web)
                dialog.web_browse_button.click()
                items = dialog.message_bar.items()
                assert len(items) == 1
                message = connect.connection_status().message
                assert any(
                    message in label.text()
                    for label in items[0].findChildren(QLabel)
                )
                combo.setCurrentIndex(local)
                assert not dialog.message_bar.items()
    finally:
        project.clear()
        assert utils.unloadPlugin("qtiles")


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
            from qtiles.features.export.domain.formats import TilesWriterMode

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
            assert target.read_bytes() == b"output"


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
