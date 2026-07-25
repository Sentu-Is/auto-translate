from __future__ import annotations

import ctypes
import time
from dataclasses import dataclass
from typing import Any


class ClipboardError(Exception):
    pass


@dataclass(frozen=True)
class ClipboardSnapshot:
    text: str | None


class ClipboardManager:
    """Text clipboard abstraction using pywin32 with sequence-based waiting."""

    def __init__(self, win32clipboard_module: Any | None = None) -> None:
        if win32clipboard_module is None:
            try:
                import win32clipboard as win32clipboard_module
            except ImportError as exc:
                raise ClipboardError(
                    "Falta pywin32; instálalo para usar el portapapeles global"
                ) from exc
        self._clipboard = win32clipboard_module

    def sequence_number(self) -> int:
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())

    def snapshot(self) -> ClipboardSnapshot:
        return ClipboardSnapshot(self.get_text(required=False))

    def restore(self, snapshot: ClipboardSnapshot) -> None:
        if snapshot.text is not None:
            self.set_text(snapshot.text)

    def get_text(self, *, required: bool = True) -> str | None:
        clipboard = self._clipboard
        for attempt in range(10):
            try:
                clipboard.OpenClipboard()
                try:
                    if not clipboard.IsClipboardFormatAvailable(
                        clipboard.CF_UNICODETEXT
                    ):
                        if required:
                            raise ClipboardError(
                                "El portapapeles no contiene texto Unicode"
                            )
                        return None
                    value = clipboard.GetClipboardData(clipboard.CF_UNICODETEXT)
                    return str(value)
                finally:
                    clipboard.CloseClipboard()
            except ClipboardError:
                raise
            except Exception as exc:
                if attempt == 9:
                    raise ClipboardError(
                        f"No se pudo leer el portapapeles: {exc}"
                    ) from exc
                time.sleep(0.01)
        return None

    def set_text(self, text: str) -> None:
        clipboard = self._clipboard
        for attempt in range(10):
            try:
                clipboard.OpenClipboard()
                try:
                    clipboard.EmptyClipboard()
                    clipboard.SetClipboardText(text, clipboard.CF_UNICODETEXT)
                    return
                finally:
                    clipboard.CloseClipboard()
            except Exception as exc:
                if attempt == 9:
                    raise ClipboardError(
                        f"No se pudo escribir en el portapapeles: {exc}"
                    ) from exc
                time.sleep(0.01)

    def wait_for_text_change(
        self, previous_sequence: int, timeout_ms: int
    ) -> str | None:
        deadline = time.perf_counter() + timeout_ms / 1000
        while time.perf_counter() < deadline:
            if self.sequence_number() != previous_sequence:
                value = self.get_text(required=False)
                if value is not None:
                    return value
            time.sleep(0.01)
        return None
