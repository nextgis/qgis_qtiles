from pathlib import Path
from string import Template
from typing import Type

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QFile, QIODevice

from qtiles.features.export.domain.formats import ViewerMode
from qtiles.shared.exceptions import (
    TileGenerationError,
    TileGenerationWarning,
)

VIEWER_RESOURCES = {
    ViewerMode.LEAFLET: (
        "css/leaflet.css",
        "css/images/layers.png",
        "js/leaflet.js",
    ),
    ViewerMode.OPENLAYERS: (
        "css/ol.css",
        "js/ol.js",
        "OPENLAYERS-LICENSES.txt",
    ),
}


def ensure_operation_succeeded(
    is_successful: bool,
    *,
    log_message: str,
    user_message: str,
    detail: str,
    warning: bool = False,
) -> None:
    """Raise a tile generation issue when an operation reports failure."""
    if is_successful:
        return

    issue_class: Type[Exception]
    issue_class = TileGenerationWarning if warning else TileGenerationError
    raise issue_class(
        log_message=log_message,
        user_message=user_message,
        detail=detail,
    )


def copy_resource(qrc_path: str, target: Path) -> None:
    """
    Copy a file from Qt resource system (`qrc_path`) to filesystem.

    :param qrc_path: Path to the resource inside the Qt resource system.
    :param target: Destination path on the filesystem.
    :returns: None.
    """
    file = QFile(qrc_path)
    # fmt: off
    ensure_operation_succeeded(
        file.open(QIODevice.OpenModeFlag.ReadOnly),
        log_message=f"Failed to open viewer resource: {qrc_path}",
        user_message=QgsApplication.translate(
            "utils", "Viewer files were not fully generated."
        ),
        detail=QgsApplication.translate(
            "utils",
            "Could not read the embedded viewer resource '{path}'."
        ).format(path=qrc_path),
        warning=True,
    )
    # fmt: on

    data = file.readAll()
    file.close()

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(bytes(data))
    except OSError as error:
        raise TileGenerationWarning(
            log_message=f"Failed to write viewer resource to disk: {target}",
            user_message=QgsApplication.translate(
                "utils", "Viewer files were not fully generated."
            ),
            detail=QgsApplication.translate(
                "utils", "Could not write the viewer resource to '{path}'."
            ).format(path=target, error=str(error)),
        ) from error


def copy_viewer_assets(viewer_dir: Path, mode: ViewerMode) -> None:
    """Copy the resources for the selected HTML viewer."""
    for resource in (
        *VIEWER_RESOURCES[mode],
        "css/viewer.css",
        "js/viewer.js",
    ):
        copy_resource(
            f":/plugins/qtiles/resources/{resource}", viewer_dir / resource
        )


class ViewerTemplate(Template):
    """Use an @ delimiter so JavaScript template literals remain untouched."""

    delimiter = "@"
