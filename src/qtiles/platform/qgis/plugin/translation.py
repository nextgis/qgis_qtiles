import logging
from contextlib import ExitStack
from pathlib import Path
from typing import Dict, List, Tuple

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QTranslator

from ...errors import FilesystemError, QtError
from ..localization import interface_language

logger = logging.getLogger(__name__)


class TranslationService:
    """Own the translation catalogs installed for a plugin session."""

    def __init__(self) -> None:
        self._catalogs: List[Tuple[Path, str]] = []
        self._translators: Dict[Path, QTranslator] = {}

    def add(self, directory: Path, prefix: str) -> None:
        """Register a catalog directory and filename prefix for startup."""
        self._catalogs.append((directory, prefix))

    def start(self, lifetime: ExitStack) -> None:
        """Load registered catalogs and schedule removal at shutdown."""
        lifetime.callback(self.unload)
        for directory, prefix in self._catalogs:
            self.load(directory, prefix)

    def load(self, path: Path, key: str) -> None:
        """Install the active language catalog if available.

        :param path: Directory containing compiled Qt translation catalogs.
        :param key: Catalog prefix, as in ``key_<language>.qm``.
        """
        catalog = path / f"{key}_{interface_language()}.qm"
        try:
            catalog = catalog.resolve()
        except (OSError, RuntimeError, ValueError) as error:
            raise FilesystemError(
                f"Could not resolve translation catalog {catalog}"
            ) from error
        if catalog in self._translators:
            return

        try:
            translator = QTranslator()
            if not translator.load(str(catalog)):
                logger.debug(f"Translator {catalog} wasn't loaded")
                return

            if not QgsApplication.installTranslator(translator):
                logger.error(f"Translator {catalog} wasn't installed")
                return
        except RuntimeError as error:
            raise QtError(f"Could not install translator {catalog}") from error

        self._translators[catalog] = translator

    def unload(self) -> None:
        """Release all installed translators in reverse load order."""
        while self._translators:
            self._translators.popitem()
