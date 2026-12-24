from typing import Callable, Optional

from qgis.core import (
    QgsGeometry,
    QgsTask,
)

from qtiles.features.tile_grid.domain.inventory import (
    TileInventory,
)
from qtiles.features.tile_grid.infrastructure.polygon import (
    filter_polygon_inventory,
)
from qtiles.plugin.logging import logger


class PolygonInventoryTask(QgsTask):
    def __init__(
        self,
        candidates: TileInventory,
        polygon: QgsGeometry,
        on_finished: Callable[["PolygonInventoryTask", bool], None],
    ) -> None:
        super().__init__("QTiles: calculate polygon tile coverage")
        self._candidates = candidates
        self._polygon = QgsGeometry(polygon)
        self._on_finished: Optional[
            Callable[["PolygonInventoryTask", bool], None]
        ] = on_finished
        self.inventory: Optional[TileInventory] = None

    def run(self) -> bool:
        try:
            self.inventory = filter_polygon_inventory(
                self._candidates, self._polygon, self.isCanceled
            )
            return self.inventory is not None
        except Exception:
            logger.exception("Failed to calculate polygon tile coverage")
            return False

    def finished(self, result: bool) -> None:
        callback, self._on_finished = self._on_finished, None
        if callback is not None:
            callback(self, result)

    def abandon(self) -> None:
        self._on_finished = None
        self.cancel()
