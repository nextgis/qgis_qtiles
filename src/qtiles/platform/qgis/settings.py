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

from enum import Enum
from typing import Callable, Generic, Optional, Type, TypeVar, Union, overload

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QSettings


def sync_profile_settings(settings: QgsSettings) -> None:
    """Flush the shared profile cache and report errors hidden by QgsSettings."""
    profile = QSettings()
    if profile.fileName() != settings.fileName():
        profile = QSettings(settings.fileName(), QSettings.Format.IniFormat)
    profile.sync()
    if profile.status() != QSettings.Status.NoError:
        raise OSError("Could not synchronize QGIS profile settings")


class SettingsGroup:
    """Scope relative setting keys to a group in the supplied QGIS store."""

    def __init__(
        self, group: str, settings: Optional[QgsSettings] = None
    ) -> None:
        self._group = group
        self._settings = QgsSettings() if settings is None else settings

    def _key(self, name: str) -> str:
        return f"{self._group}/{name}"


_Value = TypeVar("_Value")
_Stored = TypeVar("_Stored")


class Setting(Generic[_Value, _Stored]):
    """Map a typed attribute to its encoded profile value."""

    def __init__(
        self,
        key: str,
        default: _Stored,
        *,
        decode: Callable[[_Stored], _Value],
        encode: Callable[[_Value], _Stored],
        stored_type: Optional[type] = None,
    ) -> None:
        self._key = key
        self._default = default
        self._stored_type = stored_type or type(default)
        self._decode = decode
        self._encode = encode

    @overload
    def __get__(
        self, instance: None, owner: Type[SettingsGroup]
    ) -> "Setting[_Value, _Stored]": ...

    @overload
    def __get__(
        self, instance: SettingsGroup, owner: Type[SettingsGroup]
    ) -> _Value: ...

    def __get__(
        self,
        instance: Optional[SettingsGroup],
        owner: Type[SettingsGroup],
    ) -> Union["Setting[_Value, _Stored]", _Value]:
        if instance is None:
            return self
        key = instance._key(self._key)
        # Typed QVariant conversion can turn a missing integer into zero.
        if self._default is None and not instance._settings.contains(key):
            return self._decode(self._default)
        try:
            stored = instance._settings.value(
                key, defaultValue=self._default, type=self._stored_type
            )
        except (TypeError, ValueError):
            return self._decode(self._default)
        return self._decode(stored)

    def __set__(self, instance: SettingsGroup, value: _Value) -> None:
        key = instance._key(self._key)
        stored = self._encode(value)
        if stored is None and self._default is None:
            instance._settings.remove(key)
        else:
            instance._settings.setValue(key, stored)


def _identity(value: _Value) -> _Value:
    return value


def setting(key: str, default: _Value) -> Setting[_Value, _Value]:
    """Store and retrieve a value without conversion."""
    return Setting(key, default, encode=_identity, decode=_identity)


def optional_setting(
    key: str, stored_type: Type[_Value]
) -> Setting[Optional[_Value], Optional[_Value]]:
    """Return None for a missing key and remove the key on assignment of None."""
    return Setting[Optional[_Value], Optional[_Value]](
        key, None, encode=_identity, decode=_identity, stored_type=stored_type
    )


_Enum = TypeVar("_Enum", bound=Enum)


def enum_setting_by_name(key: str, default: _Enum) -> Setting[_Enum, str]:
    """Persist enum member names as profile strings."""
    members = type(default).__members__
    return Setting(
        key,
        default.name,
        decode=lambda name: members.get(name, default),
        encode=lambda member: type(default)(member).name,
    )


def enum_setting_by_value(key: str, default: _Enum) -> Setting[_Enum, object]:
    """Persist enum values and use the default for unrecognized values."""

    def decode(value: object) -> _Enum:
        try:
            return type(default)(value)
        except ValueError:
            return default

    return Setting(
        key,
        default.value,
        decode=decode,
        encode=lambda member: type(default)(member).value,
    )
