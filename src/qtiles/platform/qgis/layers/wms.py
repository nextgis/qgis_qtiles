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

from types import MappingProxyType
from typing import Any, Dict, Mapping, Optional
from urllib.parse import unquote

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsMapLayer,
    QgsProviderRegistry,
)

from ...errors import PlatformCapabilityUnavailableError, QgisError


def restore_wms_source_crs(layer: QgsMapLayer) -> None:
    """Apply the CRS explicitly encoded in a WMS provider URI, if valid."""
    try:
        crs_id = decode_wms_uri(layer.source()).get("crs")
        if crs_id is not None:
            crs = QgsCoordinateReferenceSystem.fromOgcWmsCrs(crs_id)
            if crs.isValid():
                layer.setCrs(crs)
    except (RuntimeError, TypeError) as error:
        raise QgisError("Could not restore the WMS source CRS") from error


def decode_wms_uri(source: str) -> Dict[str, Any]:
    """Read WMS provider parameters, including fully encoded service URLs."""
    try:
        metadata = _wms_metadata()
        if metadata is None:
            return {}
        parameters = metadata.decodeUri(source)
    except (RuntimeError, TypeError) as error:
        raise QgisError("Could not decode the WMS URI") from error

    url = parameters.get("url")
    # Older providers can leave the entire URL encoded. Skip URLs whose
    # scheme is already decoded: their remaining escapes belong to the URL.
    if isinstance(url, str) and "://" not in url:
        decoded_url = unquote(url)
        if "://" in decoded_url:
            parameters["url"] = decoded_url
    return parameters


_DEFAULT_PARAMETERS = MappingProxyType(
    {
        "contextualWMSLegend": "0",  # Request the legend without a map extent.
        "dpiMode": "7",  # QGIS (1), UMN MapServer (2), and GeoServer (4).
        "featureCount": "10",  # Maximum features requested by GetFeatureInfo.
        "tilePixelRatio": "0",  # Server-side tile pixel ratio is unspecified.
    }
)


def encode_wms_uri(uri_params: Mapping[str, Any]) -> str:
    """Encode WMS parameters using the QGIS provider.

    :param uri_params: Provider parameters overriding the QGIS UI defaults.
    :raises PlatformCapabilityUnavailableError: If the provider is absent.
    :raises QgisError: If the provider fails to encode the URI.
    """
    qgis_uri_params: Dict[str, Any] = dict(_DEFAULT_PARAMETERS)
    qgis_uri_params.update(uri_params)

    encoded_uri = encode_tile_uri(qgis_uri_params)
    return _normalize_empty_styles(encoded_uri, qgis_uri_params)


def encode_tile_uri(parameters: Mapping[str, Any]) -> str:
    """Encode WMS-provider parameters without adding WMS request defaults."""
    metadata = _wms_metadata()
    if metadata is None:
        raise PlatformCapabilityUnavailableError(
            "QGIS WMS provider is unavailable"
        )
    try:
        return metadata.encodeUri(dict(parameters))
    except (RuntimeError, TypeError) as error:
        raise QgisError("Could not encode the WMS URI") from error


def _wms_metadata() -> Optional[Any]:
    try:
        registry = QgsProviderRegistry.instance()
        return (
            registry.providerMetadata("wms") if registry is not None else None
        )
    except RuntimeError as error:
        raise QgisError("Could not look up the QGIS WMS provider") from error


def _normalize_empty_styles(
    encoded_uri: str,
    uri_params: Mapping[str, Any],
) -> str:
    if uri_params.get("styles") != "":
        return encoded_uri

    if encoded_uri == "styles=":
        return "styles"

    normalized_uri = encoded_uri.replace("&styles=&", "&styles&")
    if normalized_uri.startswith("styles=&"):
        normalized_uri = "styles&" + normalized_uri[len("styles=&") :]

    if normalized_uri.endswith("&styles="):
        normalized_uri = normalized_uri[:-1]

    return normalized_uri
