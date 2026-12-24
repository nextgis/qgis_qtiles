from pathlib import Path

from qgis.PyQt.QtWidgets import QWidget

from qtiles.ui_kit.components import AboutDialog

from .identity import PACKAGE_NAME


def open_about(parent: QWidget) -> None:
    package = Path(__file__).parents[1]
    dialog = AboutDialog(
        PACKAGE_NAME,
        parent,
        components_path=package / "assets/components/index.json",
        package_path=package,
    )
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
