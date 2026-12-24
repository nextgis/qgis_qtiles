import re

from qgis.PyQt.QtCore import QCoreApplication

from qtiles.features.export.domain.formats import TilesWriterMode

FORBIDDEN_NAME_CHARS = '/\\:*?"<>|'
UNSAFE_NAME_PATTERN = re.compile(
    f"[{re.escape(FORBIDDEN_NAME_CHARS)}\x00-\x1f]+"
)


def file_dialog_filter(mode: TilesWriterMode) -> str:
    filters = {
        TilesWriterMode.ZIP: "ZIP archives (*.zip *.ZIP)",
        TilesWriterMode.MBTILES: "MBTiles databases (*.mbtiles *.MBTILES)",
        TilesWriterMode.PMTILES: "PMTiles archives (*.pmtiles *.PMTILES)",
        TilesWriterMode.NGM: "NextGIS Mobile archive (*.ngrc)",
    }
    return QCoreApplication.translate("TilesWriterMode", filters[mode])
