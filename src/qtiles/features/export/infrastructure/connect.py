import re
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Optional, Tuple

from qgis import utils
from qgis.core import QgsFeedback
from qgis.PyQt.QtCore import (
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    pyqtSignal,
)

from qtiles.features.export.domain.formats import ViewerMode
from qtiles.platform.qt.qobject import is_qobject_alive

_PACKAGE = "nextgis_connect"


def translate_web(text: str) -> str:
    return QCoreApplication.translate("WebExport", text)


class WebExportUnavailable(Exception):
    """Report a missing prerequisite for publishing to NextGIS Web."""


@dataclass(frozen=True)
class WebTarget:
    """Track a group in the live model until the export is submitted."""

    index: QPersistentModelIndex
    connection_id: str


@dataclass
class WebPublication:
    """Own the render staging directory until the Connect job takes it."""

    target: WebTarget
    name: str
    bounds: Tuple[float, float, float, float]
    mode: ViewerMode
    staging: TemporaryDirectory
    add_to_project: bool = False

    @property
    def archive(self) -> Path:
        return Path(self.staging.name) / "tiles.zip"

    def project_resource_id(
        self, tileset_id: int, wms_id: Optional[int]
    ) -> Optional[int]:
        if not self.add_to_project:
            return None
        return wms_id if self.mode is ViewerMode.WMS else tileset_id


def _connect_module(suffix: str) -> Any:
    return import_module(f"{_PACKAGE}.{suffix}")


@dataclass(frozen=True)
class ConnectStatus:
    """Current resource model or a localized explanation for the user."""

    message: str = ""
    model: Optional[QObject] = None


def connection_status() -> ConnectStatus:
    """Check the QGIS registry before accessing the Connect 4 resource API."""
    version = utils.pluginMetadata(_PACKAGE, "version")
    if version == "__error__" and _PACKAGE not in utils.available_plugins:
        return ConnectStatus(
            translate_web(
                "Install NextGIS Connect 4.x to publish to NextGIS Web."
            )
        )
    match = re.match(r"^[vV]?(\d+)(?:\.|$)", (version or "").strip())
    if match is None:
        return ConnectStatus(
            translate_web(
                "Check the installed version of NextGIS Connect. QTiles requires Connect 4.x."
            )
        )
    major = int(match[1])
    if major >= 5:
        return ConnectStatus(
            translate_web(
                "Update QTiles to publish with NextGIS Connect 5.0 or later."
            )
        )
    if major < 4:
        return ConnectStatus(
            translate_web("Update NextGIS Connect to version 4.x.")
        )
    if not utils.isPluginLoaded(_PACKAGE):
        return ConnectStatus(
            translate_web("Enable the NextGIS Connect plugin.")
        )

    unavailable = translate_web(
        "NextGIS Connect is not ready. Check that the plugin started successfully."
    )
    try:
        model = getattr(utils.plugins.get(_PACKAGE), "resource_model", None)
        if not is_qobject_alive(model) or not callable(
            getattr(model, "_startJob", None)
        ):
            return ConnectStatus(unavailable)
        if not model.connection_id or not model.is_connected:
            return ConnectStatus(
                translate_web(
                    "Configure and connect to a Web GIS in NextGIS Connect."
                )
            )
        if not model.is_ngw_version_supported:
            return ConnectStatus(
                translate_web(
                    "The connected Web GIS version is not supported by NextGIS Connect."
                )
            )
    except (
        ImportError,
        AttributeError,
        AssertionError,
        RuntimeError,
        TypeError,
    ):
        return ConnectStatus(unavailable)
    return ConnectStatus(model=model)


def group_from_index(index: QModelIndex) -> Any:
    resource = index.data(Qt.ItemDataRole.UserRole)
    if getattr(resource, "type_id", None) == "resource_group":
        return resource
    return None


def target_index(model: Any, target: WebTarget) -> QModelIndex:
    index = QModelIndex(target.index)
    if (
        index.isValid()
        and index.model() is model
        and target.connection_id == model.connection_id
        and group_from_index(index) is not None
    ):
        return index
    raise WebExportUnavailable(
        translate_web(
            "Select a resource group on the current Web GIS connection."
        )
    )


def add_resource_to_project(
    model: Any, target: WebTarget, resource_id: int
) -> None:
    """Import a published resource using Connect's native layer importer."""
    target_index(model, target)
    index = model.index_from_id(resource_id)
    if index is None or not index.isValid():
        raise WebExportUnavailable(
            translate_web(
                "The published resource is not in the NextGIS Connect tree."
            )
        )
    # Connect 4 owns the model in its resource dock but has no public import API.
    dock = QObject.parent(model)
    import_indices = getattr(dock, "_NgConnectDock__download_indices", None)
    if not callable(import_indices):
        raise WebExportUnavailable(
            translate_web("The NextGIS Connect layer importer is unavailable.")
        )
    import_indices([index])


def start_publication(
    model: Any, publication: WebPublication
) -> Tuple[Any, Any]:
    """Transfer staging ownership to a job in the Connect resource model."""
    index = target_index(model, publication.target)
    if model._isIndexLockedByJob(index):
        raise WebExportUnavailable(
            translate_web(
                "The selected group is busy in NextGIS Connect. Try again when the operation finishes."
            )
        )
    group = group_from_index(index)
    job_base = _connect_module(
        "legacy.ngw.qt.qt_ngw_resource_model_job"
    ).NGWResourceModelJob
    creator = _connect_module(
        "legacy.ngw.core.ngw_resource_creator"
    ).ResourceCreator

    class QTilesPublicationJob(job_base):
        progress = pyqtSignal(int)  # pyright: ignore[reportCallIssue]

        def __init__(self) -> None:
            super().__init__()
            self._feedback = QgsFeedback()
            self.tileset_url: Optional[str] = None
            self.project_resource_id: Optional[int] = None
            self.publication_url: Optional[str] = None
            self.service_url: Optional[str] = None
            self.publication_failed = False
            self.mode = publication.mode
            self.project_target = publication.target

        def _upload_progress(
            self, total: int, done: int, percent: Optional[float] = None
        ) -> None:
            if percent is None:
                percent = 100 * done / total if total else 0
            self.progress.emit(max(0, min(100, int(percent))))

        def _creating_tileset(self) -> None:
            self.statusChanged.emit(
                translate_web("Creating tileset on NextGIS Web…")
            )

        def _create_webmap(self, tileset: Any) -> Any:
            self.statusChanged.emit(translate_web("Creating a web map…"))
            module = _connect_module("legacy.ngw.core.ngw_webmap")
            layer = module.NGWWebMapLayer(
                tileset.resource_id,
                tileset.display_name,
                is_visible=True,
                transparency=None,
                legend=None,
            )
            return module.NGWWebMap.create_in_group(
                self.unique_resource_name(
                    translate_web("{name} — Web map").format(
                        name=tileset.display_name
                    ),
                    group,
                ),
                group,
                [layer.toDict()],
                bbox=publication.bounds,
                feedback=self._feedback,
            )

        def _create_wms(self, tileset: Any) -> Any:
            self.statusChanged.emit(translate_web("Creating a WMS service…"))
            # Connect's WMS helper does not accept cancellation feedback.
            service_class = _connect_module(
                "legacy.ngw.core.ngw_wms_service"
            ).NGWWmsService
            connection = group.res_factory.connection
            tileset_id = tileset.resource_id
            params = {
                "resource": {
                    "cls": service_class.type_id,
                    "parent": {"id": group.resource_id},
                    "display_name": self.unique_resource_name(
                        f"{tileset.display_name} — WMS", group
                    ),
                },
                service_class.type_id: {
                    "layers": [
                        {
                            "resource_id": tileset_id,
                            "keyname": f"ngw_id_{tileset_id}",
                            "display_name": tileset.display_name,
                            "min_scale_denom": None,
                            "max_scale_denom": None,
                        }
                    ],
                },
            }
            response = connection.post(
                group.get_api_collection_url(),
                params=params,
                feedback=self._feedback,
            )
            return group.res_factory.get_resource(
                response["id"], feedback=self._feedback
            )

        def _publish_additional_result(self, tileset: Any) -> Optional[int]:
            if self.mode is ViewerMode.TMS:
                server_url = tileset.connection.server_url.rstrip("/")
                self.service_url = (
                    f"{server_url}/api/component/render/tile?resource={tileset.resource_id}"
                    "&nd=204&z={z}&x={x}&y={y}"
                )
            elif self.mode is ViewerMode.WEBMAP:
                webmap = self._create_webmap(tileset)
                self.putAddedResourceToResult(webmap, is_main=True)
                self.publication_url = webmap.preview_url
            elif self.mode is ViewerMode.WMS:
                service = self._create_wms(tileset)
                self.putAddedResourceToResult(service, is_main=True)
                self.service_url = f"{service.get_absolute_api_url()}/wms"
                return service.resource_id
            return None

        def _do(self) -> None:
            try:
                self._raise_if_canceled()
                self.statusChanged.emit(
                    translate_web("Uploading tiles to NextGIS Web…")
                )
                metadata = creator.resource_created_by_metadata()
                tileset = creator.create_tileset(
                    group,
                    str(publication.archive),
                    self.unique_resource_name(publication.name, group),
                    self._upload_progress,
                    self._creating_tileset,
                    metadata=metadata,
                    feedback=self._feedback,
                )
                self.tileset_url = tileset.get_absolute_url()
                if self.mode in (ViewerMode.TMS, ViewerMode.WMS):
                    # The WMS service itself has no layer preview.
                    self.publication_url = tileset.preview_url
                self.putAddedResourceToResult(tileset, is_main=True)
                wms_id = None
                if self.mode.is_web_publication:
                    try:
                        self._raise_if_canceled()
                        wms_id = self._publish_additional_result(tileset)
                    except Exception as error:
                        self.publication_failed = True
                        if not self._is_canceled():
                            self.warningOccurred.emit(error)
                self.project_resource_id = publication.project_resource_id(
                    tileset.resource_id, wms_id
                )
            finally:
                publication.staging.cleanup()

    worker = QTilesPublicationJob()
    # Connect 4 has no public API to enqueue resource jobs. Its model updates
    # the resource tree and owns the worker/thread through this entry point.
    job = model._startJob(worker, index)

    def stop_before_reset() -> None:
        if job not in model.jobs:
            return
        # Connect resets its job list and node indexes on a connection switch.
        # Finish this worker first so the old job cannot update the new tree.
        job.cancel_and_wait()
        model._unlockIndexesByJob(job)
        model.jobs.remove(job)
        job.deleteLater()

    def disconnect_reset() -> None:
        if is_qobject_alive(model):
            model.modelAboutToBeReset.disconnect(stop_before_reset)

    model.modelAboutToBeReset.connect(stop_before_reset)
    job.destroyed.connect(disconnect_reset)
    return job, worker
