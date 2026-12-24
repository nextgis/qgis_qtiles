from contextlib import ExitStack
from pathlib import Path
from typing import Callable, List, Set, Tuple

from qgis.core import QgsProcessingProvider, QgsProcessingRegistry

from .translation import TranslationService

StartComponent = Callable[[ExitStack], None]


class ProcessingService:
    """Register providers lazily and remove them when the plugin stops."""

    def __init__(
        self, processing_registry: Callable[[], QgsProcessingRegistry]
    ) -> None:
        self._processing_registry = processing_registry
        self._providers: List[Callable[[], QgsProcessingProvider]] = []

    def add(self, create: Callable[[], QgsProcessingProvider]) -> None:
        """Schedule a fresh provider for each session."""
        self._providers.append(create)

    def start(self, lifetime: ExitStack) -> None:
        """Register providers, retaining cleanup for each successful registration."""
        if not self._providers:
            return
        processing_registry = self._processing_registry()
        for create in self._providers:
            provider = create()
            provider_id = provider.id()
            if not processing_registry.addProvider(provider):
                raise RuntimeError(
                    f"Could not register Processing provider {provider_id}"
                )
            lifetime.callback(processing_registry.removeProvider, provider)


class PluginServices:
    """Compose startup order: translations, configured components, then algorithms."""

    def __init__(
        self,
        root: Path,
        translations: TranslationService,
        providers: ProcessingService,
    ) -> None:
        self._root = root
        self._translations = translations
        self._providers = providers
        self._components: List[Tuple[StartComponent, bool]] = []

    def translation(self, directory: str, *, prefix: str) -> None:
        """Register a catalog directory relative to the installed plugin."""
        self._translations.add(self._root / directory, prefix)

    def processing(self, create: Callable[[], QgsProcessingProvider]) -> None:
        """Create the provider after the session components have started."""
        self._providers.add(create)

    def desktop(self, start: StartComponent) -> None:
        """Run the component once the desktop interface is available."""
        self._components.append((start, True))

    def shared(self, start: StartComponent) -> None:
        """Run the component for both desktop and Processing-only sessions."""
        self._components.append((start, False))

    def lifecycle(self) -> "ServiceLifecycle":
        """Capture the configured startup order for a new session."""
        components = [
            (self._translations.start, False),
            *self._components,
            (self._providers.start, False),
        ]
        return ServiceLifecycle(components)


class ServiceLifecycle:
    """Track started components across Processing and desktop entry points."""

    def __init__(self, components: List[Tuple[StartComponent, bool]]) -> None:
        self._components = components
        self._started: Set[int] = set()
        self._cleanup = ExitStack()

    def start(self, *, gui: bool) -> None:
        """Start missing components. Call stop after a partial startup failure."""
        for index, (start, desktop_only) in enumerate(self._components):
            if index in self._started or (desktop_only and not gui):
                continue
            self._started.add(index)
            lifetime = self._cleanup.enter_context(ExitStack())
            start(lifetime)

    def stop(self) -> None:
        """Release components in reverse order and allow a fresh start."""
        try:
            self._cleanup.close()
        finally:
            self._started.clear()
