import ctypes

from src.windows_input import INPUT, INPUT_UNION, KEYBDINPUT, MOUSEINPUT


def test_sendinput_structures_match_windows_x64_abi():
    """Windows x64 requires sizeof(INPUT) == 40 for SendInput."""
    assert ctypes.sizeof(KEYBDINPUT) == 24
    assert ctypes.sizeof(MOUSEINPUT) == 32
    assert ctypes.sizeof(INPUT_UNION) == 32
    assert ctypes.sizeof(INPUT) == 40
