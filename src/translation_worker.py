from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from src.translation_contracts import (
    TranslationResult,
    TranslationServiceProtocol,
)


class WorkerSignals(QObject):
    started = Signal()
    succeeded = Signal(object)
    failed = Signal(str)
    failed_exception = Signal(object)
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
            self.signals.failed_exception.emit(exc)
            self.signals.failed.emit(_safe_error(exc))
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()


def service_initialize_worker(
    service: TranslationServiceProtocol,
) -> ServiceWorker:
    def initialize() -> None:
        service.initialize()

    return ServiceWorker(initialize)


def translation_worker(service: TranslationServiceProtocol, text: str) -> ServiceWorker:
    def translate() -> TranslationResult:
        return service.translate(text)

    return ServiceWorker(translate)


def connection_test_worker(
    service: TranslationServiceProtocol,
) -> ServiceWorker:
    return ServiceWorker(service.test_connection)


def usage_worker(service: TranslationServiceProtocol) -> ServiceWorker:
    return ServiceWorker(service.get_usage)


def _safe_error(error: Exception) -> str:
    message = str(error).replace("\r", " ").replace("\n", " ").strip()
    return message[:500] or error.__class__.__name__
