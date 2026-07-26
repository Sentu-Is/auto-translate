from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

from src.clipboard_manager import ClipboardManager, ClipboardSnapshot
from src.translation_contracts import (
    TranslationResult,
    TranslationServiceProtocol,
)
from src.windows_input import WindowsInput, wait_ms

LOGGER = logging.getLogger(__name__)


class SelectionWorkflowError(Exception):
    pass


class WorkflowBusyError(SelectionWorkflowError):
    pass


class PasswordFieldError(SelectionWorkflowError):
    pass


class CopyTimeoutError(SelectionWorkflowError):
    pass


class RestoreWindowMismatchError(SelectionWorkflowError):
    pass


class RestoreContentMismatchError(SelectionWorkflowError):
    pass


class OperationCancelledError(SelectionWorkflowError):
    pass


@dataclass(frozen=True)
class ReplacementRecord:
    original: str
    translation: str
    window_handle: int
    timestamp: float
    clipboard_before: ClipboardSnapshot | None


@dataclass(frozen=True)
class WorkflowTimings:
    copy_ms: float
    inference_ms: float
    paste_ms: float
    cache_hit: bool


class SelectionWorkflow:
    """Coordinates one global selection replacement outside the UI thread."""

    def __init__(
        self,
        service: TranslationServiceProtocol,
        clipboard: ClipboardManager,
        windows_input: WindowsInput,
        behavior_config: dict[str, Any],
    ) -> None:
        self.service = service
        self.clipboard = clipboard
        self.windows_input = windows_input
        self.behavior = behavior_config
        self.last_replacement: ReplacementRecord | None = None
        self.last_timings = WorkflowTimings(0.0, 0.0, 0.0, False)
        self._operation_lock = threading.Lock()
        self._cancel_event = threading.Event()

    @property
    def busy(self) -> bool:
        return self._operation_lock.locked()

    def cancel_pending(self) -> None:
        self._cancel_event.set()

    def translate_selection(self) -> WorkflowTimings:
        if not self._operation_lock.acquire(blocking=False):
            raise WorkflowBusyError("Ya hay una traducción en curso")
        try:
            self._cancel_event.clear()
            return self._translate_selection_locked()
        finally:
            self._operation_lock.release()

    def _translate_selection_locked(self) -> WorkflowTimings:
        if self.windows_input.is_password_field():
            raise PasswordFieldError(
                "La traducción se canceló porque el campo parece ser una contraseña"
            )

        target_window = self.windows_input.foreground_window()
        snapshot = (
            self.clipboard.snapshot()
            if self.behavior["preserve_original_clipboard"]
            else None
        )
        previous_sequence = self.clipboard.sequence_number()
        copy_started = time.perf_counter()
        if self.behavior["select_all_before_copy"]:
            self.windows_input.select_all()
            # Some external controls apply Ctrl+A asynchronously. Sending Ctrl+C
            # immediately can otherwise copy nothing, even though both inputs arrive.
            wait_ms(self.behavior.get("selection_settle_ms", 60))
        self.windows_input.copy()
        timeout_ms = self.behavior["copy_timeout_ms"]
        first_attempt_ms = max(1, round(timeout_ms * 0.65))
        original = self.clipboard.wait_for_text_change(
            previous_sequence, first_attempt_ms
        )
        if original is None:
            # Rich editors and remote/virtualized controls occasionally drop the
            # first copy after a programmatic selection. One retry is safe because
            # the text is only accepted after a new clipboard sequence is observed.
            LOGGER.info("Primer Ctrl+C sin texto; reintentando la copia")
            self.windows_input.copy()
            original = self.clipboard.wait_for_text_change(
                previous_sequence, max(1, timeout_ms - first_attempt_ms)
            )
        copy_ms = (time.perf_counter() - copy_started) * 1000
        if original is None or not original.strip():
            raise CopyTimeoutError(
                "No apareció texto nuevo en el portapapeles; verifica la selección"
            )

        try:
            result = self.service.translate(original)
        except Exception:
            if snapshot is not None:
                self.clipboard.restore(snapshot)
            raise
        if self._cancel_event.is_set():
            if snapshot is not None:
                self.clipboard.restore(snapshot)
            raise OperationCancelledError(
                "La aplicación se está cerrando; no se reemplazó el texto"
            )
        paste_started = time.perf_counter()
        self.clipboard.set_text(result.text)
        if self.behavior["replace_selected_text"]:
            self.windows_input.paste()
            wait_ms(self.behavior["paste_delay_ms"])
        paste_ms = (time.perf_counter() - paste_started) * 1000

        self.last_replacement = ReplacementRecord(
            original=original,
            translation=result.text,
            window_handle=target_window,
            timestamp=time.time(),
            clipboard_before=snapshot,
        )
        if snapshot is not None and self.behavior["restore_clipboard_after_paste"]:
            self.clipboard.restore(snapshot)
        timings = WorkflowTimings(
            copy_ms=copy_ms,
            inference_ms=result.elapsed_ms,
            paste_ms=paste_ms,
            cache_hit=result.from_cache,
        )
        self.last_timings = timings
        LOGGER.info(
            "Reemplazo completado: copia_ms=%.1f inferencia_ms=%.1f "
            "pegado_ms=%.1f cache=%s",
            copy_ms,
            result.elapsed_ms,
            paste_ms,
            result.from_cache,
        )
        return timings

    def translate_clipboard(self) -> TranslationResult:
        if not self._operation_lock.acquire(blocking=False):
            raise WorkflowBusyError("Ya hay una traducción en curso")
        try:
            text = self.clipboard.get_text()
            if not text or not text.strip():
                raise SelectionWorkflowError("El portapapeles no contiene texto")
            result = self.service.translate(text)
            self.clipboard.set_text(result.text)
            return result
        finally:
            self._operation_lock.release()

    def restore_original(self) -> None:
        if not self._operation_lock.acquire(blocking=False):
            raise WorkflowBusyError("Ya hay una operación en curso")
        try:
            record = self.last_replacement
            if record is None:
                raise SelectionWorkflowError("No hay un reemplazo para restaurar")
            active = self.windows_input.foreground_window()
            if active != record.window_handle:
                raise RestoreWindowMismatchError(
                    "La ventana activa es distinta de la ventana traducida"
                )
            if not self.behavior["select_all_before_copy"]:
                raise SelectionWorkflowError(
                    "Selecciona manualmente la traducción antes de restaurar "
                    "cuando Ctrl+A automático está desactivado"
                )
            current_snapshot = (
                self.clipboard.snapshot()
                if self.behavior["preserve_original_clipboard"]
                else None
            )
            self.windows_input.select_all()
            wait_ms(self.behavior.get("selection_settle_ms", 60))
            sequence = self.clipboard.sequence_number()
            self.windows_input.copy()
            current_text = self.clipboard.wait_for_text_change(
                sequence, self.behavior["copy_timeout_ms"]
            )
            if (
                current_text is None
                or current_text.strip() != record.translation.strip()
            ):
                if current_snapshot is not None:
                    self.clipboard.restore(current_snapshot)
                raise RestoreContentMismatchError(
                    "El contenido actual ya no coincide con la última traducción"
                )
            self.clipboard.set_text(record.original)
            self.windows_input.paste()
            wait_ms(self.behavior["paste_delay_ms"])
            if (
                current_snapshot is not None
                and self.behavior["restore_clipboard_after_paste"]
            ):
                self.clipboard.restore(current_snapshot)
            LOGGER.info("Texto original restaurado en la ventana objetivo")
        finally:
            self._operation_lock.release()
