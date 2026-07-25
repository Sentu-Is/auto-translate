from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

LOGGER = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

NAMED_KEYS = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ESCAPE": 0x1B,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
}


class HotkeyError(Exception):
    pass


@dataclass(frozen=True)
class ParsedHotkey:
    modifiers: int
    virtual_key: int


def parse_hotkey(value: str) -> ParsedHotkey:
    parts = [part.strip().upper() for part in value.split("+") if part.strip()]
    if not parts:
        raise HotkeyError("El hotkey está vacío")
    modifiers = MOD_NOREPEAT
    key: int | None = None
    for part in parts:
        if part == "CTRL":
            modifiers |= MOD_CONTROL
        elif part == "ALT":
            modifiers |= MOD_ALT
        elif part == "SHIFT":
            modifiers |= MOD_SHIFT
        elif part == "WIN":
            modifiers |= MOD_WIN
        elif key is not None:
            raise HotkeyError("El hotkey sólo puede tener una tecla principal")
        elif part.startswith("F") and part[1:].isdigit():
            number = int(part[1:])
            if not 1 <= number <= 24:
                raise HotkeyError("La tecla de función debe estar entre F1 y F24")
            key = 0x6F + number
        elif len(part) == 1 and part.isalnum() and part.isascii():
            key = ord(part)
        elif part in NAMED_KEYS:
            key = NAMED_KEYS[part]
        else:
            raise HotkeyError(f"Tecla no admitida: {part}")
    if key is None:
        raise HotkeyError("Falta la tecla principal")
    parsed = ParsedHotkey(modifiers, key)
    if _is_reserved(parsed):
        raise HotkeyError("Windows reserva esa combinación; elige otra")
    return parsed


def _is_reserved(hotkey: ParsedHotkey) -> bool:
    modifiers = hotkey.modifiers & ~MOD_NOREPEAT
    return (
        (modifiers == MOD_ALT and hotkey.virtual_key in {0x09, 0x73})
        or (modifiers == (MOD_CONTROL | MOD_ALT) and hotkey.virtual_key == 0x2E)
        or (modifiers == MOD_WIN and hotkey.virtual_key in {ord("L"), ord("D")})
    )


class _NativeFilter(QAbstractNativeEventFilter):
    def __init__(self, owner: HotkeyManager) -> None:
        super().__init__()
        self.owner = owner

    def nativeEventFilter(self, _event_type, message):
        msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
        if msg.message == WM_HOTKEY:
            self.owner._dispatch(int(msg.wParam))
        return False


class HotkeyManager(QObject):
    activated = Signal(str)
    registration_failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._user32 = ctypes.windll.user32
        self._filter = _NativeFilter(self)
        self._ids_to_names: dict[int, str] = {}
        self._enabled = False
        app = QCoreApplication.instance()
        if app is None:
            raise HotkeyError("Debe existir una QApplication antes de crear hotkeys")
        app.installNativeEventFilter(self._filter)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def register(self, hotkeys: dict[str, str]) -> None:
        self.unregister_all()
        registered: list[int] = []
        try:
            for identifier, (name, value) in enumerate(hotkeys.items(), start=1):
                parsed = parse_hotkey(value)
                success = self._user32.RegisterHotKey(
                    None, identifier, parsed.modifiers, parsed.virtual_key
                )
                if not success:
                    raise HotkeyError(
                        f"No se pudo registrar {value}; puede estar ocupado"
                    )
                registered.append(identifier)
                self._ids_to_names[identifier] = name
                LOGGER.info("Hotkey registrado: %s=%s", name, value)
        except Exception:
            for identifier in registered:
                self._user32.UnregisterHotKey(None, identifier)
            self._ids_to_names.clear()
            self._enabled = False
            raise
        self._enabled = True

    def unregister_all(self) -> None:
        for identifier in tuple(self._ids_to_names):
            self._user32.UnregisterHotKey(None, identifier)
        self._ids_to_names.clear()
        self._enabled = False

    def set_enabled(self, enabled: bool, hotkeys: dict[str, str]) -> None:
        if enabled:
            self.register(hotkeys)
        else:
            self.unregister_all()

    def _dispatch(self, identifier: int) -> None:
        name = self._ids_to_names.get(identifier)
        if name:
            self.activated.emit(name)

    def close(self) -> None:
        self.unregister_all()
        app = QCoreApplication.instance()
        if app is not None:
            app.removeNativeEventFilter(self._filter)
