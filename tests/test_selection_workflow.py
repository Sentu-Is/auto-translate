from __future__ import annotations

import pytest

from src.clipboard_manager import ClipboardSnapshot
from src.config_manager import ConfigManager
from src.selection_workflow import (
    RestoreWindowMismatchError,
    SelectionWorkflow,
    WorkflowBusyError,
)
from src.translation_service import TranslationResult


class FakeClipboard:
    def __init__(self, copied_text="hola", initial="antes"):
        self.current = initial
        self.copied_text = copied_text
        self.restored = None

    def snapshot(self):
        return ClipboardSnapshot(self.current)

    def sequence_number(self):
        return 1

    def wait_for_text_change(self, _sequence, _timeout):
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

    def translate(self, text):
        return TranslationResult([f"EN:{text}"], 12.5, 0, "cpu")


def make_workflow():
    behavior = ConfigManager.defaults()["behavior"]
    behavior["paste_delay_ms"] = 0
    return SelectionWorkflow(FakeService(), FakeClipboard(), FakeInput(), behavior)


def test_replacement_and_restore_preserve_clipboard_when_enabled():
    workflow = make_workflow()
    workflow.behavior["restore_clipboard_after_paste"] = True

    timings = workflow.translate_selection()
    workflow.restore_original()

    assert timings.inference_ms == 12.5
    assert workflow.last_replacement.original == "hola"
    assert workflow.clipboard.current == "antes"
    assert workflow.windows_input.events == [
        "select_all",
        "copy",
        "paste",
        "select_all",
        "paste",
    ]


def test_restore_refuses_different_window():
    workflow = make_workflow()
    workflow.translate_selection()
    workflow.windows_input.window = 99

    with pytest.raises(RestoreWindowMismatchError):
        workflow.restore_original()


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
