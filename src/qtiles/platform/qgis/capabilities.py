# NextGIS Connect
# Copyright (C) 2026  NextGIS
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or any
# later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.

from typing import TYPE_CHECKING

from qgis import core as qgis_core

from ..errors import QgisError
from .versions import (
    QGIS_3_34,
    QGIS_3_42,
    QGIS_3_42_2,
    QGIS_3_44,
    qgis_version,
)

if TYPE_CHECKING:
    from qgis.gui import QgisInterface


def is_mvt_supported() -> bool:
    """Return whether QGIS exposes vector tile layers and the MVT provider."""
    layer_type = getattr(qgis_core.Qgis, "LayerType", None)
    if getattr(layer_type, "VectorTile", None) is None:
        legacy_layer_type = getattr(qgis_core, "QgsMapLayerType", None)
        if getattr(legacy_layer_type, "VectorTileLayer", None) is None:
            return False

    if getattr(qgis_core, "QgsVectorTileLayer", None) is None:
        return False

    registry_class = getattr(qgis_core, "QgsProviderRegistry", None)
    if registry_class is None:
        return False

    try:
        registry = registry_class.instance()
        return (
            registry is not None
            and registry.providerMetadata("vectortile") is not None
        )
    except RuntimeError as error:
        raise QgisError(
            "Could not check the QGIS vector tile provider"
        ) from error


def has_project_export_action_api(iface: "QgisInterface") -> bool:
    """Return whether QGIS exposes the full Project Export action API."""
    return all(
        callable(getattr(iface, name, None))
        for name in (
            "projectImportExportMenu",
            "addProjectExportAction",
            "removeProjectExportAction",
        )
    )


def has_working_path_preprocessor() -> bool:
    """Return whether layer paths can be restored via the preprocessor."""
    # https://github.com/qgis/QGIS/issues/58112
    version = qgis_version()
    return (version.major, version.minor) != (QGIS_3_34.major, QGIS_3_34.minor)


def has_escaped_message_log() -> bool:
    """Return whether QGIS escapes plain text sent to the message log."""
    # https://github.com/qgis/QGIS/issues/45834
    return qgis_version() >= QGIS_3_42_2


def has_message_log_tab_selection() -> bool:
    """Return whether openMessageLog accepts a tab name."""
    return qgis_version() >= QGIS_3_44


def rich_text_preserves_leading_whitespace() -> bool:
    """Return whether QgsRichTextEditor handles leading HTML whitespace."""
    return qgis_version() >= QGIS_3_42
