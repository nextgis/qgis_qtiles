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

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class MaterialSymbol(str, Enum):
    """Bundled Material Symbols available to reusable controls."""

    ADD = "add"
    ADD_LINK = "add_link"
    ADD_PHOTO_ALTERNATE = "add_photo_alternate"
    ATTACH_FILE = "attach_file"
    ATTACH_FILE_ADD = "attach_file_add"
    ATTACH_FILE_OFF = "attach_file_off"
    BACKSPACE = "backspace"
    BALANCE = "balance"
    CHECK = "check"
    CHEVRON_LEFT = "chevron_left"
    CHEVRON_RIGHT = "chevron_right"
    CLOSE_SMALL = "close_small"
    CLOUD = "cloud"
    CLOUD_ALERT = "cloud_alert"
    CLOUD_OFF = "cloud_off"
    COLORS = "colors"
    COMPUTER = "computer"
    CONTENT_COPY = "content_copy"
    DATA_OBJECT = "data_object"
    DELETE_FOREVER = "delete_forever"
    DESCRIPTION = "description"
    DOWNLOAD = "download"
    DOWNLOAD_FOR_OFFLINE = "download_for_offline"
    EDIT_DOCUMENT = "edit_document"
    EXCLAMATION = "exclamation"
    EXPLORE = "explore"
    FIBER_MANUAL_RECORD = "fiber_manual_record"
    FILE_OPEN = "file_open"
    FONT_DOWNLOAD = "font_download"
    FORMAT_BOLD = "format_bold"
    FORMAT_H1 = "format_h1"
    FORMAT_H2 = "format_h2"
    FORMAT_H3 = "format_h3"
    FORMAT_ITALIC = "format_italic"
    FORMAT_LIST_BULLETED = "format_list_bulleted"
    FORMAT_LIST_NUMBERED = "format_list_numbered"
    FORMAT_PARAGRAPH = "format_paragraph"
    FORMAT_STRIKETHROUGH = "format_strikethrough"
    FORMAT_UNDERLINED = "format_underlined"
    FULLSCREEN = "fullscreen"
    FULLSCREEN_EXIT = "fullscreen_exit"
    GLOBE_2_CANCEL = "globe_2_cancel"
    GLOBE_ASIA = "globe_asia"
    HELP = "help"
    HOME_WORK = "home_work"
    HOURGLASS = "hourglass"
    INBOX = "inbox"
    INDETERMINATE_QUESTION_BOX = "indeterminate_question_box"
    INFO = "info"
    KEYBOARD_ARROW_LEFT = "keyboard_arrow_left"
    KEYBOARD_ARROW_RIGHT = "keyboard_arrow_right"
    LIST = "list"
    LIST_ALT = "list_alt"
    MANAGE_SEARCH = "manage_search"
    MAP_SEARCH = "map_search"
    MENU = "menu"
    MORE_HORIZ = "more_horiz"
    MORE_VERT = "more_vert"
    OPEN_IN_NEW = "open_in_new"
    PANORAMA_PHOTOSPHERE = "panorama_photosphere"
    PHOTO = "photo"
    QUESTION_MARK = "question_mark"
    RESET_COLORS = "reset_colors"
    ROTATE_90_DEGREES_CCW = "rotate_90_degrees_ccw"
    ROTATE_90_DEGREES_CW = "rotate_90_degrees_cw"
    SELECT = "select"
    SORT = "sort"
    STETHOSCOPE = "stethoscope"
    SYNC = "sync"
    SYNC_DESKTOP = "sync_desktop"
    TABLE_CHART = "table_chart"
    TAG = "tag"
    TROUBLESHOOT = "troubleshoot"
    UNDO = "undo"
    UPDATE = "update"
    UPLOAD = "upload"
    VISIBILITY = "visibility"
    VISIBILITY_OFF = "visibility_off"
    VRPANO = "vrpano"
    ZOOM_IN = "zoom_in"
    ZOOM_OUT = "zoom_out"


@dataclass(frozen=True)
class MaterialVariant:
    """Filter SVG exports by their source parameters (before palette tinting)."""

    size_dp: Optional[int] = None
    color: Optional[str] = None
    fill: Optional[int] = None
    weight: Optional[int] = None
    grade: Optional[int] = None
    optical_size: Optional[int] = None

    def matches(self, candidate: "MaterialVariant") -> bool:
        """Match specified parameters, ignoring case and a leading # in colors."""
        for key, value in vars(self).items():
            if value is None:
                continue
            actual = getattr(candidate, key)
            if key == "color" and actual is not None:
                if value.lstrip("#").upper() == actual.lstrip("#").upper():
                    continue
            if value != actual:
                return False
        return True
