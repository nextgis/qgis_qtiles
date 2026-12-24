import platform
from pathlib import Path
from typing import ClassVar

from qgis.PyQt.QtCore import QSettings

from qtiles.features.export.domain.constants import DEFAULT_METATILE_SIZE
from qtiles.features.export.domain.formats import ViewerControls, ViewerMode
from qtiles.platform.qgis.settings import (
    SettingsGroup,
    optional_setting,
    setting,
    sync_profile_settings,
)
from qtiles.plugin.identity import (
    COMPANY_NAME,
    PLUGIN_SETTINGS_NAME,
)
from qtiles.plugin.logging import logger

_SETTINGS_PREFIX = f"{COMPANY_NAME}/{PLUGIN_SETTINGS_NAME}"


class ExportSettings(SettingsGroup):
    """Persistent tile export preferences in the active QGIS profile."""

    last_output_dir = setting("lastOutputDir", str(Path.home()))
    min_zoom = setting("minZoom", 0)
    max_zoom = setting("maxZoom", 18)
    # An absent size lets each writer choose its own default.
    tile_size = optional_setting("tileSize", int)
    metatile_size = setting("metatileSize", DEFAULT_METATILE_SIZE)
    prefer_processing = setting("preferProcessing", False)
    dpi = setting("dpi", 96)
    # Index in the full format list, independent of the filtered combo box.
    tile_output_format = setting("tileOutputFormat", 0)
    jpg_quality = setting("jpgQuality", 70)
    enable_antialiasing = setting("enableAntialiasing", True)
    transparent_background = setting("transparentBackground", True)
    render_outside_tiles = setting("renderOutsideTiles", False)
    clip_to_extent = setting("clipToExtent", False)
    show_extent = setting("showExtent", True)
    snap_extent = setting("snapExtent", False)
    show_tile_grid = setting("showTileGrid", True)
    show_tile_labels = setting("showTileLabels", True)
    use_tms_convention = setting("useTmsConvention", False)
    use_mbtiles_compression = setting("useMbtilesCompression", False)
    write_json_metadata = setting("writeJsonMetadata", False)
    write_overview = setting("writeOverview", False)
    write_mapurl = setting("writeMapurl", False)
    add_to_project = setting("addToProject", False)

    __is_updated: ClassVar[bool] = False

    def __init__(self) -> None:
        super().__init__(_SETTINGS_PREFIX)
        if not ExportSettings.__is_updated:
            try:
                self.__migrate_from_qsettings()
            except OSError:
                logger.warning(
                    "Could not migrate export settings", exc_info=True
                )
            else:
                ExportSettings.__is_updated = True

    @property
    def viewer_mode(self) -> ViewerMode:
        """Return the saved viewer choice, honoring the former Leaflet option."""
        if not self._settings.contains(self._key("viewerMode")):
            return (
                ViewerMode.LEAFLET
                if self._settings.value(
                    self._key("writeLeafletViewer"), False, type=bool
                )
                else ViewerMode.NONE
            )
        value = self._settings.value(
            self._key("viewerMode"), ViewerMode.NONE.value, type=str
        )
        try:
            return ViewerMode(value)
        except ValueError:
            return ViewerMode.NONE

    @viewer_mode.setter
    def viewer_mode(self, value: ViewerMode) -> None:
        self._settings.setValue(self._key("viewerMode"), value.value)

    @property
    def web_publication(self) -> ViewerMode:
        """Return the additional result selected for NextGIS Web exports."""
        default = (
            ViewerMode.WEBMAP
            if self._settings.value(
                self._key("publishWebMap"), False, type=bool
            )
            else ViewerMode.NONE
        )
        try:
            mode = ViewerMode(
                self._settings.value(
                    self._key("webPublication"), default.value, type=str
                )
            )
        except ValueError:
            return default
        return mode if mode.is_web_publication else ViewerMode.NONE

    @web_publication.setter
    def web_publication(self, mode: ViewerMode) -> None:
        self._settings.setValue(self._key("webPublication"), mode.value)

    @property
    def viewer_controls(self) -> ViewerControls:
        defaults = ViewerControls()
        return ViewerControls(
            **{
                name: self._settings.value(
                    self._key(f"viewerControls/{name}"),
                    default,
                    type=bool,
                )
                for name, default in vars(defaults).items()
            }
        )

    @viewer_controls.setter
    def viewer_controls(self, value: ViewerControls) -> None:
        for name, checked in vars(value).items():
            self._settings.setValue(
                self._key(f"viewerControls/{name}"), checked
            )

    def __migrate_from_qsettings(self) -> None:
        """Move legacy preferences into the active QGIS profile once."""
        old_settings = QSettings(COMPANY_NAME, PLUGIN_SETTINGS_NAME)
        if platform.system() != "Darwin" and len(old_settings.allKeys()) == 0:
            return

        settings_key_map = {
            "minZoom": "minZoom",
            "maxZoom": "maxZoom",
            "tileWidth": "tileSize",
            "format": "tileOutputFormat",
            "quality": "jpgQuality",
            "enable_antialiasing": "enableAntialiasing",
            "renderOutsideTiles": "renderOutsideTiles",
            "use_tms_filenames": "useTmsConvention",
            "use_mbtiles_compression": "useMbtilesCompression",
            "write_json": "writeJsonMetadata",
            "write_overview": "writeOverview",
            "write_mapurl": "writeMapurl",
            "write_viewer": "writeLeafletViewer",
        }

        migrated = []
        for old_key, new_key in settings_key_map.items():
            value = old_settings.value(old_key)
            if value is not None:
                key = self._key(new_key)
                if not self._settings.contains(key):
                    self._settings.setValue(key, value)
                migrated.append(old_key)

        # A failed write can still be visible in the shared QSettings cache.
        if migrated:
            sync_profile_settings(self._settings)
            for old_key in migrated:
                old_settings.remove(old_key)

        # remove deprecated settings
        for deprecated_key in (
            "rootDir",
            "extentCanvas",
            "extentFull",
            "extentLayer",
            "keepRatio",
            "outputToDir",
            "outputToDir_Path",
            "outputToNGM",
            "outputToNGM_Path",
            "outputToZip",
            "outputToZip_Path",
            "tileHeight",
            "transparency",
        ):
            old_settings.remove(deprecated_key)
