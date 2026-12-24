from qgis.core import (
    Qgis,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingFeedback,
)

from .versions import QGIS_3_38, qgis_version


def finish_processing_run(
    algorithm: QgsProcessingAlgorithm,
    context: QgsProcessingContext,
    feedback: QgsProcessingFeedback,
    success: bool,
) -> None:
    """Complete a prepared algorithm in its context's owning thread."""
    if qgis_version() >= QGIS_3_38:
        algorithm.postProcess(context, feedback, success)
    elif success:
        algorithm.postProcess(context, feedback)


def supports_background_execution(algorithm: QgsProcessingAlgorithm) -> bool:
    """Check the no-threading flag on old and new Processing APIs."""
    if hasattr(Qgis, "ProcessingAlgorithmFlag"):
        return not bool(
            algorithm.flags() & Qgis.ProcessingAlgorithmFlag.NoThreading
        )
    return not bool(
        algorithm.flags() & getattr(QgsProcessingAlgorithm, "FlagNoThreading")
    )
