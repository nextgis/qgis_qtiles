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

from typing import Union

from qgis.PyQt.QtCore import QByteArray, QMimeData
from qgis.PyQt.QtGui import QClipboard, QGuiApplication, QImage, QPixmap

from ..errors import PlatformCapabilityUnavailableError, QtError

ClipboardBytes = Union[QByteArray, bytes, bytearray]
ClipboardImage = Union[QImage, QPixmap]


class Clipboard:
    """Provide application clipboard operations."""

    def set_data(
        self,
        mime_type: str,
        data: ClipboardBytes,
        text: str = "",
    ) -> None:
        """Set arbitrary MIME data on the application clipboard."""
        try:
            mime_data = QMimeData()
            mime_data.setData(mime_type, data)
            if text:
                mime_data.setText(text)
        except (RuntimeError, TypeError) as error:
            raise QtError("Could not prepare clipboard data") from error
        self._set_mime_data(mime_data)

    def set_mime_data(self, mime_data: QMimeData) -> None:
        """Set MIME data on the application clipboard."""
        self._set_mime_data(mime_data)

    def mime_data(self) -> QMimeData:
        """Return the clipboard MIME data, or empty data if cleared."""
        clipboard = self._clipboard()
        try:
            mime_data = clipboard.mimeData()
        except RuntimeError as error:
            raise QtError("Could not read the clipboard") from error
        return mime_data if mime_data is not None else QMimeData()

    def copy_image(self, image: ClipboardImage) -> None:
        """Copy image content to the application clipboard."""
        try:
            clipboard_image = self._image_to_qimage(image)
            if clipboard_image.isNull():
                return
        except RuntimeError as error:
            raise QtError("Could not prepare a clipboard image") from error

        clipboard = self._clipboard()
        try:
            if clipboard.supportsSelection():
                clipboard.setImage(clipboard_image, QClipboard.Mode.Selection)
            clipboard.setImage(clipboard_image, QClipboard.Mode.Clipboard)
        except RuntimeError as error:
            raise QtError(
                "Could not copy an image to the clipboard"
            ) from error

    def _set_mime_data(self, mime_data: QMimeData) -> None:
        clipboard = self._clipboard()
        try:
            if clipboard.supportsSelection():
                clipboard.setMimeData(
                    self._clone_mime_data(mime_data),
                    QClipboard.Mode.Selection,
                )
            clipboard.setMimeData(mime_data, QClipboard.Mode.Clipboard)
        except (RuntimeError, TypeError) as error:
            raise QtError("Could not set the clipboard data") from error

    def _clipboard(self) -> QClipboard:
        try:
            clipboard = QGuiApplication.clipboard()
        except RuntimeError as error:
            raise QtError("Could not access the clipboard") from error
        if clipboard is None:
            raise PlatformCapabilityUnavailableError(
                "The application clipboard is unavailable"
            )
        return clipboard

    def _clone_mime_data(self, mime_data: QMimeData) -> QMimeData:
        clone = QMimeData()
        for mime_type in mime_data.formats():
            clone.setData(mime_type, mime_data.data(mime_type))
        if mime_data.hasText():
            clone.setText(mime_data.text())
        if mime_data.hasUrls():
            clone.setUrls(mime_data.urls())
        return clone

    def _image_to_qimage(self, image: ClipboardImage) -> QImage:
        if isinstance(image, QPixmap):
            return image.toImage()

        return image
