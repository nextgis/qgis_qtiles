from typing import Any, Optional

from qgis.PyQt.QtCore import (
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
)
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from qtiles.features.export.infrastructure.connect import (
    WebExportUnavailable,
    WebTarget,
    group_from_index,
    target_index,
    translate_web,
)
from qtiles.platform.qt.qobject import is_qobject_alive


class _GroupsModel(QSortFilterProxyModel):
    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        model = self.sourceModel()
        return (
            model is not None
            and group_from_index(model.index(row, 0, parent)) is not None
        )


def select_group(
    parent: QWidget, model: Any, current: Optional[WebTarget]
) -> Optional[WebTarget]:
    """Choose a resource group using the live Connect tree and lazy loading."""
    connection_id = model.connection_id
    dialog = QDialog(parent)
    dialog.setWindowTitle(translate_web("Choose a resource group"))
    dialog.resize(480, 360)
    layout = QVBoxLayout(dialog)
    tree = QTreeView(dialog)
    tree.setHeaderHidden(True)
    tree.setUniformRowHeights(True)
    proxy = _GroupsModel(tree)
    proxy.setSourceModel(model)
    tree.setModel(proxy)
    layout.addWidget(tree)
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok
        | QDialogButtonBox.StandardButton.Cancel,
        parent=dialog,
    )
    layout.addWidget(buttons)
    ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
    if ok is None:
        raise RuntimeError("Resource dialog has no OK button")
    ok.setEnabled(False)

    def update_selection(index: QModelIndex) -> None:
        ok.setEnabled(index.isValid())

    def accept() -> None:
        if tree.currentIndex().isValid():
            dialog.accept()

    selection = tree.selectionModel()
    if selection is None:
        raise RuntimeError("Resource tree has no selection model")
    selection.currentChanged.connect(update_selection)
    buttons.accepted.connect(accept)
    buttons.rejected.connect(dialog.reject)
    model.modelAboutToBeReset.connect(dialog.reject)
    model.destroyed.connect(dialog.reject)
    try:
        if model.canFetchMore(QModelIndex()):
            model.fetchMore(QModelIndex())
        if current is not None:
            try:
                index = proxy.mapFromSource(target_index(model, current))
            except WebExportUnavailable:
                pass
            else:
                tree.setCurrentIndex(index)
                tree.scrollTo(index)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        index = proxy.mapToSource(tree.currentIndex())
        target = WebTarget(QPersistentModelIndex(index), connection_id)
        target_index(model, target)
        return target
    finally:
        if is_qobject_alive(model):
            model.modelAboutToBeReset.disconnect(dialog.reject)
            model.destroyed.disconnect(dialog.reject)
        dialog.deleteLater()
