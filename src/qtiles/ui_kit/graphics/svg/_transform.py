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

import re
from typing import Mapping, Optional

from qgis.PyQt.QtCore import QByteArray
from qgis.PyQt.QtGui import QColor

_NON_REPLACEABLE_COLORS = {
    "",
    "none",
    "transparent",
    "inherit",
    "initial",
    "unset",
    "currentcolor",
}


def transform_svg(
    data: QByteArray,
    fill_color: Optional[QColor],
    stroke_color: Optional[QColor],
    replacements: Mapping[str, str],
) -> QByteArray:
    """Apply the requested presentation changes to SVG data."""
    svg_text = bytes(data).decode("utf-8")

    if fill_color is not None:
        svg_text = _replace_paint_property(
            svg_text,
            "fill",
            fill_color,
        )

    if stroke_color is not None:
        svg_text = _replace_paint_property(
            svg_text,
            "stroke",
            stroke_color,
        )

    for search_text, replacement in replacements.items():
        svg_text = svg_text.replace(search_text, replacement)

    return QByteArray(svg_text.encode("utf-8"))


def _replace_paint_property(
    svg_text: str,
    property_name: str,
    color: QColor,
) -> str:
    svg_color = color.name()

    # A constant SVG gradient carries alpha independently of the shape's
    # fill/stroke opacity, including opacity inherited from a parent.
    if color.alpha() != 255:
        gradient_id = f"tint-{property_name}"
        while gradient_id in svg_text:
            gradient_id += "-"
        gradient = (
            f'<defs><linearGradient id="{gradient_id}" gradientUnits="userSpaceOnUse">'
            f'<stop offset="0" stop-color="{svg_color}" stop-opacity="{color.alphaF()}"/>'
            "</linearGradient></defs>"
        )
        svg_text = re.sub(
            r"(<svg\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*(?<!/)>)",
            lambda match: match.group(0) + gradient,
            svg_text,
            count=1,
        )
        svg_color = f"url(#{gradient_id})"

    attribute_pattern = re.compile(
        rf"(?P<prefix>\b{property_name}\b\s*=\s*)"
        r"(?P<quote>[\"'])"
        r"(?P<value>.*?)"
        r"(?P=quote)",
        flags=re.IGNORECASE,
    )

    style_pattern = re.compile(
        rf"(?P<prefix>(?<![-\w]){property_name}"
        r"(?![-\w])\s*:\s*)"
        r"(?P<value>[^;\"'}]+)",
        flags=re.IGNORECASE,
    )

    svg_text = attribute_pattern.sub(
        lambda match: _replace_attribute_color(match, svg_color),
        svg_text,
    )

    return style_pattern.sub(
        lambda match: _replace_style_color(match, svg_color),
        svg_text,
    )


def _replace_attribute_color(
    match: re.Match,
    svg_color: str,
) -> str:
    value = match.group("value")

    if not _is_replaceable_color_value(value):
        return match.group(0)

    return (
        f"{match.group('prefix')}"
        f"{match.group('quote')}"
        f"{svg_color}"
        f"{match.group('quote')}"
    )


def _replace_style_color(match: re.Match, svg_color: str) -> str:
    value = match.group("value")
    value_without_important, important_suffix = _split_important(value)

    if not _is_replaceable_color_value(value_without_important):
        return match.group(0)

    return f"{match.group('prefix')}{svg_color}{important_suffix}"


def _is_replaceable_color_value(value: str) -> bool:
    normalized_value = value.strip()
    lowered_value = normalized_value.lower()

    if lowered_value in _NON_REPLACEABLE_COLORS:
        return False

    if lowered_value.startswith(("url(", "var(")):
        return False

    return QColor(normalized_value).isValid()


def _split_important(value: str) -> tuple:
    stripped_value = value.strip()

    if not stripped_value.lower().endswith("!important"):
        return stripped_value, ""

    return stripped_value[:-10].strip(), " !important"
