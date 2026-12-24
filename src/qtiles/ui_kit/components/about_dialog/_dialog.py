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

import importlib.util
import json
from enum import Enum
from functools import partial
from html import escape
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Union

from qgis.PyQt.QtCore import (
    QSize,
    Qt,
    QUrl,
)
from qgis.PyQt.QtGui import QDesktopServices, QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ....platform.qgis.localization import interface_language, plugin_metadata
from ...icons.brand import nextgis_logo
from ...icons.material import MaterialSymbol, material_icon
from ._html import about_html
from ._translations import translate


class _AboutTab(str, Enum):
    Information = "information_tab"
    License = "license_tab"
    Components = "components_tab"
    Contributors = "contributors_tab"

    def __str__(self) -> str:
        return str(self.value)


class AboutDialog(QDialog):
    """Show plugin information and component metadata.

    Display package metadata, license text, component information, and
    contributor links in a tabbed dialog.
    """

    _COMPONENT_ITEM_HEIGHT = 64
    _COMPONENT_BUTTON_ICON_SIZE = 16
    _COMPONENT_BUTTON_SIZE = 22
    _TAB_ICON_SIZE = 16

    def __init__(
        self,
        package_name: str,
        parent: Optional[QWidget] = None,
        components_path: Optional[Union[Path, str]] = None,
        *,
        package_path: Optional[Path] = None,
        metadata_reader: Optional[Callable[[str, str], Optional[str]]] = None,
    ) -> None:
        """Initialize the about dialog.

        :param package_name: Python package name used for metadata lookup.
        :param parent: Parent widget.
        :param components_path: Path to component metadata JSON.
        :param package_path: Installed package directory for its icon and license.
        :param metadata_reader: Optional localized metadata reader accepting a
            package name and base key. By default, read metadata through QGIS.
        """
        super().__init__(parent)
        self._package_name = package_name
        self._metadata_value = partial(
            metadata_reader or plugin_metadata, package_name
        )
        self._components_path = (
            Path(components_path) if components_path is not None else None
        )

        self._package_path = package_path
        if self._package_path is None:
            module_spec = importlib.util.find_spec(package_name)
            if module_spec and module_spec.origin:
                self._package_path = Path(module_spec.origin).parent

        self._setup_ui()
        self._tab_widget.setCurrentIndex(0)

        metadata = self._metadata()
        self._set_icon(metadata)
        self._fill_headers(metadata)
        self._fill_get_involved(metadata)
        self._fill_about(metadata)
        self._fill_license()
        self._fill_components()
        self._fill_contributors()

    def _setup_ui(self) -> None:
        self._window_title_template = translate("About {plugin_name}")
        self.setWindowTitle(self._window_title_template)
        self.resize(652, 512)

        grid_layout = QGridLayout(self)
        grid_layout.setObjectName("gridLayout")
        grid_layout.setVerticalSpacing(12)

        self._header_layout = QHBoxLayout()
        self._header_layout.setObjectName("header_layout")
        self._header_layout.setSpacing(9)

        self._info_layout = QVBoxLayout()
        self._info_layout.setObjectName("info_layout")
        self._info_layout.setSpacing(3)

        self._plugin_name_label = QLabel("{plugin_name}", self)
        self._plugin_name_label.setObjectName("plugin_name_label")
        font = self._plugin_name_label.font()
        font.setPointSize(16)
        font.setBold(True)
        self._plugin_name_label.setFont(font)
        self._plugin_name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._info_layout.addWidget(self._plugin_name_label)

        self._version_label = QLabel(translate("Version {version}"), self)
        self._version_label.setObjectName("version_label")
        self._info_layout.addWidget(self._version_label)

        self._header_layout.addLayout(self._info_layout)
        self._header_layout.addStretch(1)
        grid_layout.addLayout(self._header_layout, 0, 0)

        self._tab_widget = QTabWidget(self)
        self._tab_widget.setObjectName("tab_widget")
        self._tab_widget.setIconSize(
            QSize(self._TAB_ICON_SIZE, self._TAB_ICON_SIZE)
        )
        self._tab_widget.setTabPosition(QTabWidget.TabPosition.North)
        self._tab_widget.setDocumentMode(False)

        self._information_tab = QWidget(self._tab_widget)
        self._information_tab.setObjectName(str(_AboutTab.Information))
        information_layout = QVBoxLayout(self._information_tab)
        information_layout.setObjectName("information_layout")
        information_layout.setContentsMargins(0, 0, 0, 0)

        self._about_text_browser = QTextBrowser(self._information_tab)
        self._about_text_browser.setObjectName("about_text_browser")
        self._about_text_browser.setReadOnly(True)
        self._about_text_browser.setOpenExternalLinks(True)
        self._about_text_browser.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        information_layout.addWidget(self._about_text_browser)

        self._license_tab = QWidget(self._tab_widget)
        self._license_tab.setObjectName(str(_AboutTab.License))
        license_layout = QVBoxLayout(self._license_tab)
        license_layout.setObjectName("license_layout")
        license_layout.setContentsMargins(0, 0, 0, 0)

        self._license_text_browser = QTextBrowser(self._license_tab)
        self._license_text_browser.setObjectName("license_text_browser")
        license_layout.addWidget(self._license_text_browser)

        self._components_tab = QWidget(self._tab_widget)
        self._components_tab.setObjectName(str(_AboutTab.Components))
        components_layout = QVBoxLayout(self._components_tab)
        components_layout.setObjectName("components_layout")
        components_layout.setContentsMargins(0, 0, 0, 0)

        self._components_list_widget = QListWidget(self._components_tab)
        self._components_list_widget.setObjectName("components_list_widget")
        self._components_list_widget.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection
        )
        self._components_list_widget.setSpacing(6)
        components_layout.addWidget(self._components_list_widget)

        self._contributors_tab = QWidget(self._tab_widget)
        self._contributors_tab.setObjectName(str(_AboutTab.Contributors))
        contributors_layout = QVBoxLayout(self._contributors_tab)
        contributors_layout.setObjectName("contributors_layout")
        contributors_layout.setContentsMargins(0, 0, 0, 0)

        self._contributors_text_browser = QTextBrowser(self._contributors_tab)
        self._contributors_text_browser.setObjectName(
            "contributors_text_browser"
        )
        contributors_layout.addWidget(self._contributors_text_browser)

        self._tab_widget.addTab(
            self._information_tab, translate("Information")
        )
        self._tab_widget.addTab(self._license_tab, translate("License"))
        self._tab_widget.addTab(self._components_tab, translate("Components"))
        self._tab_widget.addTab(
            self._contributors_tab, translate("Contributors")
        )
        self._setup_tab_icons()
        grid_layout.addWidget(self._tab_widget, 2, 0)

        self._footer_layout = QHBoxLayout()
        self._footer_layout.setObjectName("footer_layout")
        self._footer_layout.setContentsMargins(0, 0, 0, 0)

        self._get_involved_button = QPushButton(
            translate("Get involved"), self
        )
        self._get_involved_button.setObjectName("get_involved_button")
        self._get_involved_button.setIcon(nextgis_logo())
        self._get_involved_button.setIconSize(QSize(18, 18))
        self._get_involved_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._footer_layout.addWidget(self._get_involved_button)

        self._button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close,
            Qt.Orientation.Horizontal,
            self,
        )
        self._button_box.setObjectName("button_box")
        self._button_box.accepted.connect(self.accept)
        self._button_box.rejected.connect(self.reject)
        self._footer_layout.addWidget(self._button_box)
        grid_layout.addLayout(self._footer_layout, 3, 0)

    def _setup_tab_icons(self) -> None:
        description_icon = material_icon(MaterialSymbol.DESCRIPTION)
        balance_icon = material_icon(MaterialSymbol.BALANCE)
        self._set_tab_icon(_AboutTab.Information, description_icon)
        self._set_tab_icon(_AboutTab.License, balance_icon)
        self._set_tab_icon(_AboutTab.Components, balance_icon)

    def _set_tab_icon(self, tab_name: _AboutTab, icon: QIcon) -> None:
        tab_index = self._tab_to_index(tab_name)
        if tab_index >= 0:
            self._tab_widget.setTabIcon(tab_index, icon)

    def _fill_headers(self, metadata: Dict[str, Optional[str]]) -> None:
        plugin_name = metadata.get("plugin_name") or self._package_name
        if "NextGIS" not in plugin_name:
            plugin_name += translate(" by NextGIS")

        header_metadata = dict(metadata)
        header_metadata["plugin_name"] = plugin_name
        header_metadata["version"] = header_metadata.get("version") or ""

        self.setWindowTitle(
            self._window_title_template.format(plugin_name=plugin_name)
        )
        self._plugin_name_label.setText(
            self._plugin_name_label.text().format_map(header_metadata)
        )
        self._version_label.setText(
            self._version_label.text().format_map(header_metadata)
        )

    def _set_icon(self, metadata: Dict[str, Optional[str]]) -> None:
        icon_path_value = metadata.get("icon_path")
        if icon_path_value is None or self._package_path is None:
            return

        header_height = max(self._info_layout.sizeHint().height(), 48)
        icon_path = self._package_path / icon_path_value
        svg_icon_path = icon_path.with_suffix(".svg")

        if svg_icon_path.exists():
            icon = QIcon(str(svg_icon_path))
            pixmap = icon.pixmap(QSize(header_height, header_height))
        else:
            pixmap = QPixmap(str(icon_path))
            if pixmap.isNull():
                return

            pixmap = pixmap.scaled(
                QSize(header_height, header_height),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

        icon_widget = QLabel(self)
        icon_widget.setPixmap(pixmap)
        icon_widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_widget.setFixedSize(pixmap.size())
        self._header_layout.insertWidget(0, icon_widget)

    def _fill_get_involved(self, metadata: Dict[str, Optional[str]]) -> None:
        get_involved_url = metadata.get("get_involved_url")
        if not get_involved_url:
            self._get_involved_button.setEnabled(False)
            return

        self._get_involved_button.clicked.connect(
            lambda checked=False, url=get_involved_url: (
                QDesktopServices.openUrl(QUrl(url))
            )
        )

    def _fill_about(self, metadata: Dict[str, Optional[str]]) -> None:
        self._about_text_browser.setHtml(about_html(metadata))

    def _fill_license(self) -> None:
        if self._package_path is None:
            self._remove_tab(_AboutTab.License)
            return
        license_path = self._package_path / "LICENSE"
        if not license_path.exists():
            self._remove_tab(_AboutTab.License)
            return

        self._license_text_browser.setPlainText(
            license_path.read_text(encoding="utf-8")
        )

    def _fill_components(self) -> None:
        components_path = self._components_path
        if components_path is None or not components_path.exists():
            self._remove_tab(_AboutTab.Components)
            return

        try:
            components_data = json.loads(
                components_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            self._remove_tab(_AboutTab.Components)
            return

        if not isinstance(components_data, list):
            self._remove_tab(_AboutTab.Components)
            return

        self._components_list_widget.clear()
        self._components_list_widget.setUniformItemSizes(True)
        self._components_list_widget.setSpacing(2)

        for component_data in components_data:
            if isinstance(component_data, str):
                component_path = (
                    components_path.parent / component_data
                ).resolve()
                try:
                    component_path.relative_to(
                        components_path.parent.resolve()
                    )
                    component_data = json.loads(
                        component_path.read_text(encoding="utf-8")
                    )
                except (OSError, ValueError):
                    continue

            if not isinstance(component_data, dict):
                continue

            item_widget = self._component_item_widget(component_data)
            if item_widget is None:
                continue

            item = QListWidgetItem()
            item.setSizeHint(QSize(0, self._COMPONENT_ITEM_HEIGHT))
            self._components_list_widget.addItem(item)
            self._components_list_widget.setItemWidget(item, item_widget)

        if self._components_list_widget.count() == 0:
            self._remove_tab(_AboutTab.Components)

    def _fill_contributors(self) -> None:
        self._remove_tab(_AboutTab.Contributors)

    def _component_item_widget(
        self, component_data: Dict[str, Any]
    ) -> Optional[QWidget]:
        title = self._component_text(component_data, "title")
        description = self._component_text(component_data, "description")
        license_url = self._component_text(component_data, "license_url")
        project_url = self._component_text(component_data, "project_url")

        if None in (title, description, license_url, project_url):
            return None

        assert title is not None
        assert description is not None
        assert license_url is not None
        assert project_url is not None

        version = self._component_text(component_data, "version")

        item_widget = QWidget(self._components_list_widget)
        item_widget.setFixedHeight(self._COMPONENT_ITEM_HEIGHT)

        content_layout = QHBoxLayout(item_widget)
        content_layout.setContentsMargins(8, 4, 8, 4)
        content_layout.setSpacing(8)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)

        title_label = QLabel(item_widget)
        title_label.setTextFormat(Qt.TextFormat.RichText)
        title_label.setWordWrap(True)
        title_label.setText(self._component_title(title, version))
        title_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        description_label = QLabel(description, item_widget)
        description_label.setWordWrap(True)
        description_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        full_title = title if version is None else f"{title} ({version})"
        title_label.setToolTip(full_title)
        description_label.setToolTip(description)

        text_layout.addWidget(title_label)
        text_layout.addWidget(description_label)

        buttons_layout = QHBoxLayout()
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout.setSpacing(0)

        license_button = self._component_button(
            icon=material_icon(MaterialSymbol.BALANCE),
            url=license_url,
            title=translate("License page"),
        )
        project_button = self._component_button(
            icon=material_icon(MaterialSymbol.OPEN_IN_NEW),
            url=project_url,
            title=translate("Project page"),
        )

        buttons_layout.addWidget(license_button)
        buttons_layout.addWidget(project_button)

        content_layout.addLayout(text_layout, 1)
        content_layout.addLayout(buttons_layout)

        return item_widget

    def _component_button(
        self, *, icon: QIcon, url: str, title: str
    ) -> QToolButton:
        button = QToolButton(self._components_list_widget)
        button.setAutoRaise(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIcon(icon)
        button.setIconSize(
            QSize(
                self._COMPONENT_BUTTON_ICON_SIZE,
                self._COMPONENT_BUTTON_ICON_SIZE,
            )
        )
        button.setFixedSize(
            QSize(self._COMPONENT_BUTTON_SIZE, self._COMPONENT_BUTTON_SIZE)
        )
        button.setToolTip(f"{title}: {url}")
        button.clicked.connect(
            lambda checked=False, url=url: QDesktopServices.openUrl(QUrl(url))
        )
        return button

    def _component_text(
        self, component_data: Dict[str, Any], key: str
    ) -> Optional[str]:
        value = component_data.get(key)
        if isinstance(value, str):
            normalized_value = value.strip()
            return normalized_value or None

        if not isinstance(value, dict):
            return None

        localized_value = value.get(interface_language(), value.get("en"))
        if not isinstance(localized_value, str):
            return None

        normalized_value = localized_value.strip()
        return normalized_value or None

    def _component_title(self, title: str, version: Optional[str]) -> str:
        escaped_title = escape(title)
        if version is None:
            return f'<span style="font-weight: 600;">{escaped_title}</span>'

        escaped_version = escape(version)
        return (
            f'<span style="font-weight: 600;">{escaped_title}</span> '
            f"({escaped_version})"
        )

    def _metadata(self) -> Dict[str, Optional[str]]:
        language = interface_language()
        metadata_value = self._metadata_value
        about = metadata_value("about") or ""
        for about_stop_phrase in (
            "Разработан",
            "Developed by",
            "Développé par",
            "Desarrollado por",
            "Sviluppato da",
            "Desenvolvido por",
        ):
            phrase_position = about.find(about_stop_phrase)
            if phrase_position > 0:
                about = about[:phrase_position]

        package_name = self._package_name.replace("qgis_", "")
        speaks_russian = language in ("be", "kk", "ky", "ru", "uk")
        main_url = (
            "https://nextgis.ru" if speaks_russian else "https://nextgis.com"
        )
        utm = (
            "utm_source=qgis_plugin&utm_medium=about"
            f"&utm_campaign=constant&utm_term={package_name}"
            f"&utm_content={language}"
        )

        return {
            "plugin_name": metadata_value("name") or self._package_name,
            "version": metadata_value("version") or "",
            "icon_path": metadata_value("icon"),
            "description": metadata_value("description"),
            "about": about,
            "authors": metadata_value("author") or "NextGIS",
            "video_url": metadata_value("video"),
            "homepage_url": metadata_value("homepage"),
            "tracker_url": metadata_value("tracker"),
            "user_guide_url": metadata_value("user_guide"),
            "main_url": main_url,
            "data_url": main_url.replace("://", "://data."),
            "get_involved_url": (
                f"https://nextgis.com/redirect/{language}/ak45prp5?{utm}"
            ),
            "community_url": "https://community.nextgis.com",
            "utm": utm,
            "speaks_russian": str(speaks_russian),
        }

    def _tab_to_index(self, tab_name: _AboutTab) -> int:
        tab = self._tab_widget.findChild(QWidget, str(tab_name))
        return self._tab_widget.indexOf(tab)

    def _remove_tab(self, tab_name: _AboutTab) -> None:
        tab_index = self._tab_to_index(tab_name)
        if tab_index >= 0:
            self._tab_widget.removeTab(tab_index)
