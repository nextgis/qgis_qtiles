from qgis.core import QgsMapSettings, QgsProject


def apply_project_scale_method(
    settings: QgsMapSettings, project: QgsProject
) -> None:
    """Apply the project's scale calculation method where supported."""
    if hasattr(settings, "setScaleMethod") and hasattr(project, "scaleMethod"):
        settings.setScaleMethod(project.scaleMethod())
