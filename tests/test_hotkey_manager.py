import pytest

pytest.importorskip("PySide6")

from src.hotkey_manager import (
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    HotkeyError,
    parse_hotkey,
)


def test_parse_function_key():
    parsed = parse_hotkey("F8")
    assert parsed.virtual_key == 0x77
    assert parsed.modifiers == MOD_NOREPEAT


def test_parse_modified_hotkey():
    parsed = parse_hotkey("Ctrl+Shift+F8")
    assert parsed.modifiers & MOD_CONTROL
    assert parsed.modifiers & MOD_SHIFT


def test_reject_reserved_hotkey():
    with pytest.raises(HotkeyError):
        parse_hotkey("Alt+F4")
