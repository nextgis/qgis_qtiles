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

from pathlib import Path
from typing import Optional, Union

from qgis.PyQt.QtCore import QByteArray, QRect, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QIcon, QIconEngine, QPainter, QPixmap
from qgis.PyQt.QtWidgets import QApplication, QStyleOption

from ..errors import InvalidSvgIconError
from ..graphics.svg import SvgRenderer
from ._icon_engine import PaintIconEngine


def svg_icon(
    source: Union[str, Path, bytes, QByteArray],
    *,
    color: Optional[str] = None,
    themed: bool = False,
) -> QIcon:
    """Keep transformed SVG scalable for both painting and pixmap requests."""
    renderer = SvgRenderer(source, themed=themed)
    if color:
        renderer.set_fill_color(color)
    if not renderer.is_valid():
        raise InvalidSvgIconError("Invalid SVG icon")
    return QIcon(_SvgEngine(renderer))


class _SvgEngine(PaintIconEngine):
    def __init__(self, renderer: SvgRenderer) -> None:
        super().__init__()
        self.renderer = renderer

    def clone(self) -> QIconEngine:
        return _SvgEngine(self.renderer)

    def actualSize(
        self, size: QSize, mode: QIcon.Mode, state: QIcon.State
    ) -> QSize:
        return self.renderer.default_size().scaled(
            size, Qt.AspectRatioMode.KeepAspectRatio
        )

    def paint(
        self,
        painter: Optional[QPainter],
        rect: QRect,
        mode: QIcon.Mode,
        state: QIcon.State,
    ) -> None:
        if painter is None:
            return
        if mode == QIcon.Mode.Normal:
            self.renderer.render(painter, QRectF(rect))
            return
        # Let the host style generate disabled/selected variants, but never
        # generate them from a fixed-size thumbnail.
        ratio = painter.device().devicePixelRatioF()
        source = QPixmap(rect.size() * ratio)
        source.fill(Qt.GlobalColor.transparent)
        source_painter = QPainter(source)
        try:
            self.renderer.render(source_painter, QRectF(source.rect()))
        finally:
            source_painter.end()
        option = QStyleOption()
        option.palette = QApplication.palette()
        variant = QApplication.style().generatedIconPixmap(
            mode, source, option
        )
        painter.drawPixmap(rect, variant)
