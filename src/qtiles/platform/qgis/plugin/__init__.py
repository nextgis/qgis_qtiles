from typing import Protocol


class QgisPlugin(Protocol):
    """Entry points QGIS may invoke on the object returned by classFactory."""

    def initGui(self) -> None:
        """Initialize the desktop entry point."""
        ...

    def initProcessing(self) -> None:
        """Initialize Processing without relying on desktop widgets."""
        ...

    def unload(self) -> None:
        """Release resources acquired by the entry points."""
        ...
