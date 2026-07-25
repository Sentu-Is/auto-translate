from PySide6.QtCore import Qt

from src.config_manager import ConfigManager
from src.ui.main_window import MainWindow


def test_main_window_has_three_pages(qtbot, tmp_path):
    paths = {
        "config": tmp_path / "config.json",
        "cache": tmp_path / "cache",
        "logs": tmp_path / "logs",
    }
    window = MainWindow(paths)
    qtbot.addWidget(window)

    assert window.navigation.count() == 3
    assert window.pages.count() == 3


def test_settings_emits_updated_hotkeys(qtbot, tmp_path):
    paths = {
        "config": tmp_path / "config.json",
        "cache": tmp_path / "cache",
        "logs": tmp_path / "logs",
    }
    window = MainWindow(paths)
    qtbot.addWidget(window)
    config = ConfigManager.defaults()
    window.settings_page.load_config(config)
    window.settings_page.primary_hotkey.setKeySequence("F9")

    with qtbot.waitSignal(window.settings_page.save_requested, timeout=1000) as signal:
        qtbot.mouseClick(window.settings_page.save_button, Qt.MouseButton.LeftButton)

    assert signal.args[0]["hotkeys"]["translate_selection"] == "F9"


def test_close_requests_shutdown_when_tray_minimize_is_disabled(qtbot, tmp_path):
    paths = {
        "config": tmp_path / "config.json",
        "cache": tmp_path / "cache",
        "logs": tmp_path / "logs",
    }
    window = MainWindow(paths)
    qtbot.addWidget(window)
    window.minimize_to_tray = False

    with qtbot.waitSignal(window.full_close_requested, timeout=1000):
        window.close()
