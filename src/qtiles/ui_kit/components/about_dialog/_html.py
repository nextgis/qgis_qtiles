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
from html import escape
from typing import Dict, Optional

from ._translations import translate

_URL_RE = re.compile(
    r"\b(?:https?://[^\s<>()]+|www\.[^\s<>()]+|"
    r"(?<!@)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,24}(?:/[^\s<>()]*)?)",
    re.IGNORECASE,
)


def about_html(metadata: Dict[str, Optional[str]]) -> str:
    """Format plugin metadata for the information tab."""
    parts = [
        _plain_text_html(metadata.get("description")),
        _plain_text_html(metadata.get("about")),
    ]

    user_guide_url = metadata.get("user_guide_url")
    if user_guide_url:
        parts.append(
            _info_link(
                translate("User Guide"),
                _url_with_query(user_guide_url, metadata["utm"]),
                user_guide_url,
            )
        )

    main_url = metadata.get("main_url")
    authors = metadata.get("authors")
    if main_url and authors:
        parts.append(
            _info_link(
                translate("Developers"),
                _url_with_query(main_url, metadata["utm"]),
                authors,
            )
        )

    homepage_url = metadata.get("homepage_url")
    if homepage_url:
        parts.append(
            _info_link(
                translate("Homepage"),
                homepage_url,
                homepage_url,
            )
        )

    community_url = metadata.get("community_url")
    if community_url:
        parts.append(
            _info_link(
                translate("Join the community"),
                _url_with_query(community_url, metadata["utm"]),
                community_url,
            )
        )

    tracker_url = metadata.get("tracker_url")
    if tracker_url:
        tracker_link = _link(tracker_url, translate("bugtracker"))
        parts.append(
            f"<p>{_html_text('Please report bugs at {tracker_link}', tracker_link=tracker_link)}</p>"
        )

    video_url = metadata.get("video_url")
    if video_url:
        parts.append(
            _info_link(
                translate("Video with an overview of the plugin"),
                video_url,
                video_url,
            )
        )

    data_url = metadata.get("data_url")
    if main_url and data_url:
        webgis_url = f"{main_url}/nextgis-com/plans"
        parts.append(
            "<p>"
            f"{escape(translate('Other helpful services by NextGIS'))}:"
            "</p>"
            "<ul>"
            "<li>"
            f"<b>{escape(translate('Convenient up-to-date data extracts for any place in the world'))}</b>: "
            f"{_link(_url_with_query(data_url, metadata['utm']), data_url)}"
            "</li>"
            "<li>"
            f"<b>{escape(translate('Fully featured Web GIS service'))}</b>: "
            f"{_link(_url_with_query(webgis_url, metadata['utm']), webgis_url)}"
            "</li>"
            "</ul>"
        )

    return (
        "<!DOCTYPE html>"
        "<html><head><meta charset='utf-8'>"
        "<style>"
        "body { font-family: sans-serif; font-size: 9pt; }"
        "p { margin-top: 0; margin-bottom: 8px; }"
        "ul { margin-top: 0; margin-bottom: 8px; }"
        "a { text-decoration: underline; }"
        "</style></head><body>"
        f"{''.join(parts)}"
        "</body></html>"
    )


def _plain_text_html(text: Optional[str]) -> str:
    if text is None:
        return ""

    lines = [
        line.strip()
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]

    result = []
    in_list = False
    for line in lines:
        if not line:
            if in_list:
                result.append("</ul>")
                in_list = False
            continue

        if line.startswith(("- ", "* ")):
            if not in_list:
                result.append("<ul>")
                in_list = True
            result.append(f"<li>{_linkify_plain_text(line[2:])}</li>")
            continue

        if in_list:
            result.append("</ul>")
            in_list = False

        result.append(f"<p>{_linkify_plain_text(line)}</p>")

    if in_list:
        result.append("</ul>")

    return "".join(result)


def _linkify_plain_text(text: str) -> str:
    result = []
    position = 0
    for match in _URL_RE.finditer(text):
        raw_url = match.group(0)
        url = raw_url.rstrip(".,;:!?)]}")
        trailing = raw_url[len(url) :]

        result.append(escape(text[position : match.start()]))
        result.append(_link(_url_href(url), url))
        result.append(escape(trailing))
        position = match.end()

    result.append(escape(text[position:]))
    return "".join(result)


def _info_link(title: str, url: str, label: str) -> str:
    return f"<p><b>{escape(title)}:</b> {_link(url, label)}</p>"


def _link(url: str, label: str) -> str:
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'


def _url_href(url: str) -> str:
    if url.lower().startswith(("http://", "https://")):
        return url
    return f"https://{url}"


def _url_with_query(url: str, query: Optional[str]) -> str:
    if not query:
        return url

    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{query.lstrip('?')}"


def _html_text(source: str, **html_values: str) -> str:
    return escape(translate(source)).format_map(html_values)
