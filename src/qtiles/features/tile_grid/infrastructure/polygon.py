import math
from typing import Callable, List, Optional

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
)

from qtiles.features.tile_grid.domain.inventory import (
    MAX_SELECTABLE_ZOOM,
    WORLD_WIDTH,
    TileBlock,
    TileInventory,
)


def polygon_rings(geometry: QgsGeometry) -> List[List[List[QgsPointXY]]]:
    """Return parts and rings, including the closing point of every ring."""
    if geometry.isMultipart():
        return geometry.asMultiPolygon()
    return [geometry.asPolygon()]


def same_polygon(
    first: Optional[QgsGeometry], second: Optional[QgsGeometry]
) -> bool:
    """Compare exact vertex order and coordinates, not geometry wrapper identity."""
    if first is None or second is None:
        return first is second
    return first.asWkb() == second.asWkb()


def project_polygon(
    geometry: QgsGeometry, crs: QgsCoordinateReferenceSystem
) -> QgsGeometry:
    """Copy a polygon to the XYZ grid CRS, segmentizing curves if necessary."""
    polygon = QgsGeometry(geometry)
    polygon.convertToStraightSegment()
    transform = QgsCoordinateTransform(
        crs,
        QgsCoordinateReferenceSystem.fromEpsgId(3857),
        QgsProject.instance(),
    )
    if polygon.transform(transform) != Qgis.GeometryOperationResult.Success:
        raise ValueError("Could not project the selection")

    # PROJ and the canonical XYZ equations can differ by a few nanometres.
    # Align only coordinates within roundoff of the grid, not real slivers.
    half = WORLD_WIDTH / 2
    step = WORLD_WIDTH / (1 << MAX_SELECTABLE_ZOOM)

    def aligned(value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Non-finite polygon coordinate")
        boundary = -half + round((value + half) / step) * step
        return boundary if abs(value - boundary) <= 2e-8 else value

    parts = [
        [
            [QgsPointXY(aligned(p.x()), aligned(p.y())) for p in ring]
            for ring in part
        ]
        for part in polygon_rings(polygon)
    ]
    return (
        QgsGeometry.fromMultiPolygonXY(parts)
        if polygon.isMultipart()
        else QgsGeometry.fromPolygonXY(parts[0])
    )


def within_xyz_world(polygon: QgsGeometry) -> QgsGeometry:
    """Keep only polygonal coverage inside the canonical Web Mercator world."""
    half = WORLD_WIDTH / 2
    world = QgsRectangle(-half, -half, half, half)
    if polygon.isEmpty() or not polygon.boundingBox().isFinite():
        return QgsGeometry()
    if world.contains(polygon.boundingBox()):
        return QgsGeometry(polygon)
    clipped = polygon.intersection(QgsGeometry.fromRect(world))
    if clipped.lastError():
        raise ValueError(clipped.lastError())
    if clipped.type() != Qgis.GeometryType.Polygon:
        clipped.convertGeometryCollectionToSubclass(Qgis.GeometryType.Polygon)
    return (
        clipped
        if clipped.type() == Qgis.GeometryType.Polygon
        else QgsGeometry()
    )


def geographic_polygon(polygon: QgsGeometry) -> QgsGeometry:
    """Convert an XYZ coverage geometry to WGS 84 for metadata and display."""
    result = QgsGeometry(polygon)
    transform = QgsCoordinateTransform(
        QgsCoordinateReferenceSystem.fromEpsgId(3857),
        QgsCoordinateReferenceSystem.fromEpsgId(4326),
        QgsProject.instance(),
    )
    if result.transform(transform) != Qgis.GeometryOperationResult.Success:
        raise ValueError("Could not derive geographic export coverage")
    return result


def block_rectangle(block: TileBlock) -> QgsRectangle:
    """Return the canonical XYZ rectangle of a tile range in Web Mercator."""
    half = WORLD_WIDTH / 2
    step = WORLD_WIDTH / (1 << block.z)
    return QgsRectangle(
        -half + block.left * step,
        half - (block.bottom + 1) * step,
        -half + (block.right + 1) * step,
        half - block.top * step,
    )


def filter_polygon_inventory(
    candidates: TileInventory,
    polygon: QgsGeometry,
    cancelled: Callable[[], bool],
) -> Optional[TileInventory]:
    """Keep tiles with positive-area overlap, retaining whole interior blocks."""
    engine = QgsGeometry.createGeometryEngine(polygon.constGet())
    if engine is None:
        raise ValueError("Could not prepare polygon tile coverage")
    engine.prepareGeometry()
    blocks = []
    for candidate in candidates.blocks:
        pending = [candidate]
        while pending:
            if cancelled():
                return None
            block = pending.pop()
            cell = QgsGeometry.fromRect(block_rectangle(block))
            shape = cell.constGet()
            if engine.contains(shape):
                blocks.append(block)
                continue
            if not engine.intersects(shape):
                continue
            # Interior/interior intersection excludes boundary-only contact.
            if not engine.relatePattern(shape, "T********"):
                continue
            if block.count == 1:
                blocks.append(block)
                continue
            if block.right - block.left >= block.bottom - block.top:
                middle = (block.left + block.right) // 2
                pending.append(
                    TileBlock(
                        block.z,
                        middle + 1,
                        block.top,
                        block.right,
                        block.bottom,
                    )
                )
                pending.append(
                    TileBlock(
                        block.z, block.left, block.top, middle, block.bottom
                    )
                )
            else:
                middle = (block.top + block.bottom) // 2
                pending.append(
                    TileBlock(
                        block.z,
                        block.left,
                        middle + 1,
                        block.right,
                        block.bottom,
                    )
                )
                pending.append(
                    TileBlock(
                        block.z, block.left, block.top, block.right, middle
                    )
                )
    return TileInventory(tuple(blocks), candidates.tms)
