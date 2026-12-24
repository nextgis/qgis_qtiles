import logging
from contextlib import contextmanager
from itertools import count
from time import perf_counter
from typing import Iterator

from qgis.core import QgsApplication, QgsScopedRuntimeProfile

logger = logging.getLogger(__name__)


class PluginProfiler:
    """Record numbered scopes in one plugin's QGIS profiler group."""

    def __init__(self, group: str) -> None:
        self._group = group
        self._sequence = count(1)

    def reset(self) -> None:
        """Clear only this plugin's measurements and restart numbering."""
        profiler = QgsApplication.profiler()
        if self._group in profiler.groups():
            profiler.clear(self._group)
        self._sequence = count(1)

    @contextmanager
    def profile(self, operation: str) -> Iterator[None]:
        """Measure an operation and log its start and finish, including on failure."""
        name = f"{next(self._sequence):03d}. {operation}"
        logger.debug("▶ Starting %s", name)
        scope = QgsScopedRuntimeProfile(name, self._group)
        started = perf_counter()
        try:
            yield
        finally:
            del scope
            logger.debug(
                "■ Finished %s in %.3f s", name, perf_counter() - started
            )
