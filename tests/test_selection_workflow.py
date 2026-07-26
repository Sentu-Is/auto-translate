from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.clipboard_manager import ClipboardSnapshot
from src.config_manager import ConfigManager
from src.selection_workflow import (
    RestoreContentMismatchError,
    RestoreWindowMismatchError,
    SelectionWorkflow,
    WorkflowBusyError,
)
from src.translation_contracts import TranslationResult


class FakeClipboard:
    def __init__(self, copied_text="hola", initial="antes"):
        self.current = initial
        self.copied_text = copied_text
        self.restored = None
        self.wait_values = []

    def snapshot(self):
        return ClipboardSnapshot(self.current)

    def sequence_number(self):
        return 1

    def wait_for_text_change(self, _sequence, _timeout):
        if self.wait_values:
            value = self.wait_values.pop(0)
            self.current = value
            return value
        self.current = self.copied_text
        return self.copied_text

    def set_text(self, value):
        self.current = value

    def get_text(self, required=True):
        return self.current

    def restore(self, snapshot):
        self.restored = snapshot
        self.current = snapshot.text


class RetryClipboard(FakeClipboard):
    def __init__(self):
        super().__init__()
        self.wait_calls = 0

    def wait_for_text_change(self, _sequence, _timeout):
        self.wait_calls += 1
        if self.wait_calls == 1:
            return None
        self.current = self.copied_text
        return self.copied_text


class FakeInput:
    def __init__(self):
        self.window = 42
        self.events = []

    def is_password_field(self):
        return False

    def foreground_window(self):
        return self.window

    def select_all(self):
        self.events.append("select_all")

    def copy(self):
        self.events.append("copy")

    def paste(self):
        self.events.append("paste")


class FakeService:
    is_ready = True

    def __init__(self):
        self.calls = 0
        self.error = None

    def translate(self, text):
        self.calls += 1
        if self.error:
            raise self.error
        return TranslationResult(
            original_text=text,
            translated_text=f"EN:{text}",
            source_language="ES",
            target_language="EN-US",
            elapsed_ms=12.5,
            from_cache=False,
            provider="deepl",
            characters_sent=len(text),
            timestamp=datetime.now(UTC),
        )


def make_workflow():
    behavior = ConfigManager.defaults()["behavior"]
    behavior["paste_delay_ms"] = 0
    return SelectionWorkflow(FakeService(), FakeClipboard(), FakeInput(), behavior)


def test_replacement_and_restore_preserve_clipboard_when_enabled():
    workflow = make_workflow()
    workflow.behavior["restore_clipboard_after_paste"] = True

    timings = workflow.translate_selection()
    workflow.clipboard.wait_values.append("EN:hola")
    workflow.restore_original()

    assert timings.inference_ms == 12.5
    assert workflow.last_replacement.original == "hola"
    assert workflow.clipboard.current == "antes"
    assert workflow.windows_input.events == [
        "select_all",
        "copy",
        "paste",
        "select_all",
        "copy",
        "paste",
    ]
    assert workflow.service.calls == 1


def test_restore_refuses_different_window():
    workflow = make_workflow()
    workflow.translate_selection()
    workflow.windows_input.window = 99

    with pytest.raises(RestoreWindowMismatchError):
        workflow.restore_original()


def test_restore_refuses_changed_content_without_api_call():
    workflow = make_workflow()
    workflow.translate_selection()
    workflow.clipboard.wait_values.append("edited translation")

    with pytest.raises(RestoreContentMismatchError):
        workflow.restore_original()
    assert workflow.service.calls == 1


def test_simultaneous_translation_is_rejected():
    workflow = make_workflow()
    acquired = workflow._operation_lock.acquire(blocking=False)
    assert acquired
    try:
        with pytest.raises(WorkflowBusyError):
            workflow.translate_selection()
    finally:
        workflow._operation_lock.release()


def test_retries_copy_once_for_slow_external_control():
    behavior = ConfigManager.defaults()["behavior"]
    behavior["selection_settle_ms"] = 0
    clipboard = RetryClipboard()
    windows_input = FakeInput()
    workflow = SelectionWorkflow(FakeService(), clipboard, windows_input, behavior)

    workflow.translate_selection()

    assert clipboard.wait_calls == 2
    assert windows_input.events.count("copy") == 2


def test_api_failure_does_not_paste_and_restores_clipboard():
    workflow = make_workflow()
    workflow.service.error = RuntimeError("simulated network error")

    with pytest.raises(RuntimeError):
        workflow.translate_selection()

    assert workflow.clipboard.current == "antes"
    assert "paste" not in workflow.windows_input.events
