from PySide6.QtCore import Qt

from src.config_manager import ConfigManager
from src.ui.main_window import MainWindow


def test_main_window_has_deepl_pages(qtbot, tmp_path):
    paths = {
        "config": tmp_path / "config.json",
        "cache": tmp_path / "cache",
        "logs": tmp_path / "logs",
    }
    window = MainWindow(paths)
    qtbot.addWidget(window)

    assert window.navigation.count() == 4
    assert window.pages.count() == 4
    assert window.navigation.item(2).text() == "DeepL"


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


def test_credentials_page_without_api_key(qtbot, tmp_path):
    from src.credential_manager import CredentialInfo

    paths = {
        "config": tmp_path / "config.json",
        "cache": tmp_path / "cache",
        "logs": tmp_path / "logs",
    }
    window = MainWindow(paths)
    qtbot.addWidget(window)

    window.credentials_page.update_credential(
        CredentialInfo(False, "none", "", "Desconocido")
    )

    assert window.credentials_page.masked_label.text() == "No configurada"
    assert window.credentials_page.test_button.isEnabled() is False


def test_credentials_page_with_exhausted_quota(qtbot, tmp_path):
    from datetime import UTC, datetime

    from src.translation_contracts import UsageResult

    paths = {
        "config": tmp_path / "config.json",
        "cache": tmp_path / "cache",
        "logs": tmp_path / "logs",
    }
    window = MainWindow(paths)
    qtbot.addWidget(window)
    window.credentials_page.update_usage(
        UsageResult(
            characters_used=500_000,
            character_limit=500_000,
            characters_remaining=0,
            percent_used=100,
            checked_at=datetime.now(UTC),
            confirmed=True,
            estimated_characters_added=0,
            status="critical",
        )
    )

    assert window.credentials_page.usage_progress.value() == 100
    assert window.credentials_page.remaining_label.text() == "0"
