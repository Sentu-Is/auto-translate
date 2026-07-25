from __future__ import annotations

import ctypes
import platform
import time
from ctypes import wintypes
from typing import ClassVar


class WindowsInputError(Exception):
    pass


INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_A = 0x41
VK_C = 0x43
VK_V = 0x56
ES_PASSWORD = 0x0020
GWL_STYLE = -16
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    """Included so INPUT has the exact native Win32 x64 layout."""

    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_: ClassVar[list[tuple[str, type[ctypes.Structure]]]] = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", INPUT_UNION)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


class WindowsInput:
    """Small SendInput abstraction; it does not install keyboard hooks."""

    def __init__(self) -> None:
        if platform.system() != "Windows":
            raise WindowsInputError("La entrada global sólo está disponible en Windows")
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.SendInput.argtypes = (
            wintypes.UINT,
            ctypes.POINTER(INPUT),
            ctypes.c_int,
        )
        self.user32.SendInput.restype = wintypes.UINT

    def select_all(self) -> None:
        self._send_ctrl_key(VK_A)

    def copy(self) -> None:
        self._send_ctrl_key(VK_C)

    def paste(self) -> None:
        self._send_ctrl_key(VK_V)

    def foreground_window(self) -> int:
        return int(self.user32.GetForegroundWindow() or 0)

    def activate_window(self, hwnd: int) -> bool:
        if not hwnd:
            return False
        return bool(self.user32.SetForegroundWindow(wintypes.HWND(hwnd)))

    def is_password_field(self) -> bool:
        """Best-effort detection for native Win32 Edit controls."""
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(info)
        if not self.user32.GetGUIThreadInfo(0, ctypes.byref(info)):
            return False
        focused = info.hwndFocus
        if not focused:
            return False
        class_name = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(focused, class_name, len(class_name))
        if class_name.value.casefold() != "edit":
            return False
        get_window_long = getattr(
            self.user32, "GetWindowLongPtrW", self.user32.GetWindowLongW
        )
        style = int(get_window_long(focused, GWL_STYLE))
        return bool(style & ES_PASSWORD)

    def _send_ctrl_key(self, virtual_key: int) -> None:
        inputs = (INPUT * 4)(
            _keyboard_input(VK_CONTROL, False),
            _keyboard_input(virtual_key, False),
            _keyboard_input(virtual_key, True),
            _keyboard_input(VK_CONTROL, True),
        )
        sent = self.user32.SendInput(len(inputs), inputs, ctypes.sizeof(INPUT))
        if sent != len(inputs):
            error_code = ctypes.get_last_error()
            detail = (
                f" (Win32 {error_code}: {ctypes.FormatError(error_code).strip()})"
                if error_code
                else ""
            )
            raise WindowsInputError(
                f"SendInput envió {sent} de {len(inputs)} eventos{detail}"
            )


def _keyboard_input(key: int, key_up: bool) -> INPUT:
    flags = KEYEVENTF_KEYUP if key_up else 0
    return INPUT(
        type=INPUT_KEYBOARD,
        union=INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=key,
                wScan=0,
                dwFlags=flags,
                time=0,
                dwExtraInfo=0,
            )
        ),
    )


def wait_ms(milliseconds: int) -> None:
    if milliseconds > 0:
        time.sleep(milliseconds / 1000)
