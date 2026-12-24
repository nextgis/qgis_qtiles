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

import logging
from abc import ABCMeta
from typing import Callable, Optional

from qgis.PyQt import sip
from qgis.PyQt.QtCore import (
    QCoreApplication,
    QEvent,
    QMetaObject,
    QObject,
    pyqtBoundSignal,
)

from ..errors import QtError

logger = logging.getLogger(__name__)


class QObjectMetaClass(ABCMeta, type(QObject)):
    """Combine abstract base classes with QObject inheritance."""


def is_qobject_alive(obj: Optional[QObject]) -> bool:
    """Return whether the wrapper still refers to a live Qt object."""
    if obj is None:
        return False
    try:
        return not sip.isdeleted(obj)
    except RuntimeError:
        return False


def disconnect_signal(
    signal: pyqtBoundSignal, slot: Optional[Callable[..., object]] = None
) -> None:
    """Disconnect a slot, or all slots when omitted, during teardown."""
    try:
        if slot is None:
            signal.disconnect()
        else:
            signal.disconnect(slot)
    except (RuntimeError, TypeError):
        logger.debug("Could not disconnect Qt signal", exc_info=True)


def disconnect_connection(connection: QMetaObject.Connection) -> None:
    """Disconnect a Qt connection handle during teardown."""
    try:
        disconnected = QObject.disconnect(connection)
    except (RuntimeError, TypeError):
        logger.debug("Could not disconnect Qt connection", exc_info=True)
    else:
        if not disconnected:
            logger.debug("Qt connection is no longer active")


def flush_deferred_delete(obj: QObject) -> None:
    """Deliver a deferred deletion for an object on the current thread."""
    try:
        obj.deleteLater()
        QCoreApplication.sendPostedEvents(obj, QEvent.Type.DeferredDelete)
    except RuntimeError as error:
        raise QtError("Could not deliver a deferred Qt deletion") from error
