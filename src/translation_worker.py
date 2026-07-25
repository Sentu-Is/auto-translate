from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from src.translation_service import TranslationResult, TranslationService


class WorkerSignals(QObject):
    started = Signal()
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()


class ServiceWorker(QRunnable):
    """Runs one service operation in QThreadPool and reports via Qt signals."""

    def __init__(self, operation: Callable[[], object]) -> None:
        super().__init__()
        self.operation = operation
        self.signals = WorkerSignals()
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        self.signals.started.emit()
        try:
            result = self.operation()
        except Exception as exc:  # noqa: BLE001 - worker reports all failures.
            self.signals.failed.emit(_safe_error(exc))
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()


def model_load_worker(service: TranslationService) -> ServiceWorker:
    def load() -> None:
        service.load()

    return ServiceWorker(load)


def translation_worker(service: TranslationService, text: str) -> ServiceWorker:
    def translate() -> TranslationResult:
        return service.translate(text)

    return ServiceWorker(translate)


def _safe_error(error: Exception) -> str:
    message = str(error).replace("\r", " ").replace("\n", " ").strip()
    return message[:500] or error.__class__.__name__
