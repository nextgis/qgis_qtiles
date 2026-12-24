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
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ...errors import AmbiguousIconError
from ._domain import MaterialVariant

_EXPORT = re.compile(
    r"(?P<name>[a-z0-9_]+)_(?P<size_dp>\d+)dp_(?P<color>[0-9a-fA-F]{6})_"
    r"FILL(?P<fill>[01])_wght(?P<weight>\d+)_GRAD(?P<grade>-?\d+)_opsz(?P<optical_size>\d+)\.svg"
)


@lru_cache(maxsize=None)
def _catalog(directory: Path) -> Dict[str, List[Tuple[MaterialVariant, Path]]]:
    catalog: Dict[str, List[Tuple[MaterialVariant, Path]]] = {}
    for path in sorted(directory.glob("*.svg")):
        match = _EXPORT.fullmatch(path.name)
        if match is None:
            continue
        variant = MaterialVariant(
            int(match["size_dp"]),
            match["color"].upper(),
            int(match["fill"]),
            int(match["weight"]),
            int(match["grade"]),
            int(match["optical_size"]),
        )
        catalog.setdefault(match["name"], []).append((variant, path))
    return catalog


def material_export_path(
    directory: Path, name: str, variant: Optional[MaterialVariant] = None
) -> Optional[Path]:
    """Resolve an exact symbol name and reject ambiguous variant requests."""
    variant = variant or MaterialVariant()
    matches = [
        path
        for candidate, path in _catalog(directory).get(name, ())
        if variant.matches(candidate)
    ]
    if len(matches) > 1:
        raise AmbiguousIconError(
            f"Ambiguous Material export for {name}: {', '.join(p.name for p in matches)}"
        )
    return matches[0] if matches else None
