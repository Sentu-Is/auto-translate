from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThreadPool, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from src.cache_manager import CacheManager
from src.clipboard_manager import ClipboardManager
from src.config_manager import ConfigError, ConfigManager
from src.credential_manager import CredentialInfo, CredentialManager
from src.deepl_translation_service import DeepLTranslationService
from src.hotkey_manager import HotkeyError, HotkeyManager
from src.logging_setup import configure_logging
from src.selection_workflow import SelectionWorkflow, WorkflowTimings
from src.startup_manager import set_start_with_windows
from src.translation_contracts import (
    ConnectionTestResult,
    InvalidApiKeyError,
    MissingApiKeyError,
    QuotaExceededError,
    TranslationResult,
    UsageResult,
)
from src.translation_worker import (
    ServiceWorker,
    connection_test_worker,
    service_initialize_worker,
    translation_worker,
    usage_worker,
)
from src.ui.main_window import MainWindow
from src.ui.tray_controller import TrayController
from src.windows_input import WindowsInput

LOGGER = logging.getLogger(__name__)


class ApplicationController(QObject):
    def __init__(
        self,
        qt_app: QApplication,
        root: Path,
        config_manager: ConfigManager,
        config: dict[str, Any],
    ) -> None:
        super().__init__()
        self.qt_app = qt_app
        self.root = root
        self.config_manager = config_manager
        self.config = config
        self.paths = {
            "config": config_manager.paths.config,
            "cache": root / "cache",
            "logs": root / "logs",
        }
        configure_logging(
            self.paths["logs"],
            config["logging"]["level"],
            config["logging"]["keep_days"],
        )
        LOGGER.info("Inicio de Selection Translator con DeepL")
        self.thread_pool = QThreadPool.globalInstance()
        self._workers: set[ServiceWorker] = set()
        self._service_initializing = False
        self._usage_refreshing = False
        self._shutting_down = False
        self._connection_state = "Sin verificar"
        self._last_latency_ms: float | None = None
        self._last_usage: UsageResult | None = None
        self._translation_enabled = True
        self._quota_blocked = False
        self._last_warned_usage_status = "normal"

        self.clipboard = ClipboardManager()
        self.windows_input = WindowsInput()
        self.credentials = CredentialManager()
        self.cache: CacheManager
        self.service: DeepLTranslationService
        self.workflow: SelectionWorkflow
        self._build_translation_components(config)

        self.window = MainWindow(self.paths)
        self.window.settings_page.load_config(config)
        self.window.credentials_page.update_credential(self.credentials.get_info())
        self.window.minimize_to_tray = config["behavior"]["minimize_to_tray"]
        self.tray = TrayController()
        self.hotkeys = HotkeyManager()
        self.usage_timer = QTimer(self)
        self.usage_timer.timeout.connect(self._usage_timer_tick)
        self._configure_usage_timer()

        self._connect_ui()
        self.tray.show()
        self._register_hotkeys(config)
        self._update_status()
        self._initialize_service()

    def _build_translation_components(self, config: dict[str, Any]) -> None:
        translation = config["translation"]
        persistent_path = (
            self.paths["cache"] / "translations.json"
            if translation["persistent_cache"]
            else None
        )
        self.cache = CacheManager(
            max_entries=translation["cache_max_entries"],
            persistent_path=persistent_path,
        )
        self.service = DeepLTranslationService(
            config,
            self.credentials,
            cache=self.cache,
        )
        self.workflow = SelectionWorkflow(
            self.service,
            self.clipboard,
            self.windows_input,
            config["behavior"],
        )

    def _connect_ui(self) -> None:
        translator = self.window.translator_page
        translator.translate_requested.connect(self.translate_manual)
        translator.copy_requested.connect(self.copy_translation)
        settings = self.window.settings_page
        settings.save_requested.connect(self.save_settings)
        settings.restore_defaults_requested.connect(self.restore_defaults)
        credentials = self.window.credentials_page
        credentials.save_key_requested.connect(self.save_api_key)
        credentials.replace_key_requested.connect(self.save_api_key)
        credentials.delete_key_requested.connect(self.delete_api_key)
        credentials.test_connection_requested.connect(self.test_connection)
        credentials.refresh_usage_requested.connect(self.refresh_usage)

        self.tray.open_requested.connect(self.show_window)
        self.tray.toggle_hotkeys_requested.connect(self.toggle_hotkeys)
        self.tray.reload_requested.connect(self.reload_configuration)
        self.tray.status_requested.connect(self.window.show_status_page)
        self.tray.credentials_requested.connect(self.window.show_credentials_page)
        self.tray.connection_test_requested.connect(self.test_connection)
        self.tray.usage_refresh_requested.connect(self.refresh_usage)
        self.tray.quit_requested.connect(self.shutdown)
        self.hotkeys.activated.connect(self._hotkey_activated)
        self.window.hidden_to_tray.connect(
            lambda: self._notify(
                "Aplicación en segundo plano",
                "F8 y F7 continúan disponibles desde la bandeja.",
            )
        )
        self.window.full_close_requested.connect(self.shutdown)

    def start(self, force_minimized: bool = False) -> None:
        info = self.credentials.get_info()
        if not info.available:
            self.window.show_credentials_page()
        elif force_minimized or self.config["behavior"]["start_minimized"]:
            self.window.hide()
        else:
            self.window.show()

    def _initialize_service(self) -> None:
        if not self.credentials.get_info().available:
            self._connection_state = "Sin API key"
            self.window.credentials_page.set_connection_error(
                "Guarda una API key para habilitar DeepL."
            )
            self._update_status()
            return
        self._service_initializing = True
        worker = service_initialize_worker(self.service)
        worker.signals.succeeded.connect(self._service_initialized)
        worker.signals.failed_exception.connect(self._service_initialization_failed)
        worker.signals.finished.connect(self._service_initialization_finished)
        self._submit(worker)

    def _service_initialized(self, _result: object) -> None:
        self._connection_state = "Sin verificar"
        self.tray.set_deepl_status(self._connection_state)
        self._update_status()
        if self.config["deepl"]["check_usage_on_startup"]:
            self.test_connection()

    def _service_initialization_failed(self, error: Exception) -> None:
        self._connection_state = "Error"
        message = _safe_error(error)
        self.window.credentials_page.set_connection_error(message)
        if isinstance(error, (MissingApiKeyError, InvalidApiKeyError)):
            self.window.show_credentials_page()
        self._update_status()

    def _service_initialization_finished(self) -> None:
        self._service_initializing = False

    def translate_manual(self, text: str) -> None:
        if not self._translation_allowed():
            self.window.translator_page.show_error(
                "La traducción está desactivada o la cuota está agotada."
            )
            return
        worker = translation_worker(self.service, text)
        worker.signals.succeeded.connect(self._manual_translation_ready)
        worker.signals.failed_exception.connect(
            lambda error: self._handle_operation_error(error, manual_translation=True)
        )
        self._submit(worker)

    def _manual_translation_ready(self, value: object) -> None:
        if isinstance(value, TranslationResult):
            self.window.translator_page.show_result(value)
            self._translation_completed(value)

    def copy_translation(self, text: str) -> None:
        try:
            self.clipboard.set_text(text)
            self._notify("Traducción copiada", "El texto está en el portapapeles.")
        except Exception as exc:  # noqa: BLE001 - UI boundary sanitizes failures.
            self._notify("Error de portapapeles", _safe_error(exc), error=True)

    def _hotkey_activated(self, name: str) -> None:
        if name != "restore_original" and not self._translation_allowed():
            self._notify(
                "Traducción no disponible",
                (
                    "La cuota está agotada; actualiza el uso."
                    if self._quota_blocked
                    else "Activa la traducción y configura una API key."
                ),
                error=True,
            )
            return
        operations: dict[str, Callable[[], object]] = {
            "translate_selection": self.workflow.translate_selection,
            "translate_clipboard": self.workflow.translate_clipboard,
            "restore_original": self.workflow.restore_original,
        }
        operation = operations.get(name)
        if operation is None:
            return
        worker = ServiceWorker(operation)
        worker.signals.succeeded.connect(
            lambda result, operation_name=name: self._workflow_succeeded(
                operation_name, result
            )
        )
        worker.signals.failed_exception.connect(
            lambda error: self._handle_operation_error(error)
        )
        self._submit(worker)

    def _workflow_succeeded(self, name: str, result: object) -> None:
        if isinstance(result, WorkflowTimings):
            cache_text = "Caché DeepL" if result.cache_hit else "DeepL API"
            self._notify(
                "Texto traducido",
                f"{cache_text} · {result.inference_ms:.1f} ms",
            )
            self._sync_estimated_usage()
        elif isinstance(result, TranslationResult):
            self._notify(
                "Portapapeles traducido",
                f"Completado en {result.elapsed_ms:.1f} ms.",
            )
            self._translation_completed(result)
        elif name == "restore_original":
            self._notify(
                "Texto restaurado",
                "Se recuperó el original sin consumir cuota.",
            )
        self._update_status()

    def _translation_completed(self, result: TranslationResult) -> None:
        self._last_latency_ms = result.elapsed_ms
        self._connection_state = (
            self._connection_state if result.from_cache else "Conectada"
        )
        self._sync_estimated_usage()
        self._update_status()

    def _handle_operation_error(
        self, error: Exception, *, manual_translation: bool = False
    ) -> None:
        message = _safe_error(error)
        if isinstance(error, (MissingApiKeyError, InvalidApiKeyError)):
            self._connection_state = "Sin API key"
            self.window.credentials_page.set_connection_error(message)
            self.window.show_credentials_page()
        elif isinstance(error, QuotaExceededError):
            self._quota_blocked = True
            self._connection_state = "Cuota agotada"
        if manual_translation:
            self.window.translator_page.show_error(message)
        self._notify("Operación cancelada", message, error=True)
        self._update_status()

    def save_api_key(self, api_key: str) -> None:
        worker = ServiceWorker(lambda: self.credentials.save_api_key(api_key))
        worker.signals.succeeded.connect(self._api_key_saved)
        worker.signals.failed_exception.connect(
            lambda error: self.window.credentials_page.show_message(
                _safe_error(error), error=True
            )
        )
        self._submit(worker)

    def _api_key_saved(self, value: object) -> None:
        if not isinstance(value, CredentialInfo):
            return
        self.window.credentials_page.update_credential(self.credentials.get_info())
        self.window.credentials_page.show_message(
            "Clave guardada en Credential Manager. Comprobando conexión…"
        )
        self._reset_service()
        self._initialize_service()

    def delete_api_key(self) -> None:
        worker = ServiceWorker(self.credentials.delete_stored_api_key)
        worker.signals.succeeded.connect(self._api_key_deleted)
        worker.signals.failed_exception.connect(
            lambda error: self.window.credentials_page.show_message(
                _safe_error(error), error=True
            )
        )
        self._submit(worker)

    def _api_key_deleted(self, _result: object) -> None:
        self.service.close()
        info = self.credentials.get_info()
        self.window.credentials_page.update_credential(info)
        self._connection_state = "Sin verificar" if info.available else "Sin API key"
        self.window.credentials_page.show_message(
            "La clave guardada fue eliminada."
            if not info.available
            else "Se eliminó la clave guardada; DEEPL_API_KEY sigue activa."
        )
        self._update_status()

    def test_connection(self) -> None:
        if not self.credentials.get_info().available:
            self.window.show_credentials_page()
            self.window.credentials_page.set_connection_error(
                "No hay una API key disponible."
            )
            return
        worker = connection_test_worker(self.service)
        worker.signals.succeeded.connect(self._connection_test_ready)
        worker.signals.failed_exception.connect(self._connection_test_failed)
        self._submit(worker)

    def _connection_test_ready(self, value: object) -> None:
        if not isinstance(value, ConnectionTestResult):
            return
        self._connection_state = "Conectada"
        self._last_latency_ms = value.latency_ms
        self.window.credentials_page.update_connection(value)
        self.tray.set_deepl_status("conectada")
        usage = self.service.estimated_usage()
        if usage is not None:
            self._apply_usage(usage)
        self._update_status()

    def _connection_test_failed(self, error: Exception) -> None:
        self._connection_state = "Error"
        self.window.credentials_page.set_connection_error(_safe_error(error))
        self._handle_operation_error(error)

    def refresh_usage(self) -> None:
        if self._usage_refreshing:
            return
        if not self.credentials.get_info().available:
            self.window.show_credentials_page()
            return
        self._usage_refreshing = True
        worker = usage_worker(self.service)
        worker.signals.succeeded.connect(self._usage_ready)
        worker.signals.failed_exception.connect(self._usage_failed)
        worker.signals.finished.connect(self._usage_finished)
        self._submit(worker)

    def _usage_ready(self, value: object) -> None:
        if isinstance(value, UsageResult):
            self._apply_usage(value)

    def _usage_failed(self, error: Exception) -> None:
        self.window.credentials_page.show_message(_safe_error(error), error=True)
        if isinstance(error, QuotaExceededError):
            self._quota_blocked = True
        self._update_status()

    def _usage_finished(self) -> None:
        self._usage_refreshing = False

    def _apply_usage(self, usage: UsageResult) -> None:
        self._last_usage = usage
        self.window.credentials_page.update_usage(usage)
        self._quota_blocked = (
            usage.percent_used is not None and usage.percent_used >= 100
        )
        if usage.percent_used is None:
            tray_text = f"{usage.characters_used:,} caracteres"
        else:
            suffix = " estimado" if not usage.confirmed else ""
            tray_text = f"{usage.percent_used:.1f}%{suffix}"
        self.tray.set_usage_status(tray_text)
        self._warn_about_usage(usage)
        self._update_status()

    def _sync_estimated_usage(self) -> None:
        usage = self.service.estimated_usage()
        if usage is not None:
            self._apply_usage(usage)

    def _warn_about_usage(self, usage: UsageResult) -> None:
        if not self.config["deepl"]["show_usage_warnings"]:
            return
        if usage.status == "normal" or usage.status == self._last_warned_usage_status:
            return
        self._last_warned_usage_status = usage.status
        self._notify(
            "Uso de DeepL",
            (
                "La cuota alcanzó el nivel crítico."
                if usage.status == "critical"
                else "La cuota superó el umbral de advertencia."
            ),
            error=usage.status == "critical",
        )

    def _usage_timer_tick(self) -> None:
        if self.service.is_ready and not self._usage_refreshing:
            self.refresh_usage()

    def _configure_usage_timer(self) -> None:
        interval_minutes = self.config["deepl"]["usage_refresh_minutes"]
        self.usage_timer.setInterval(interval_minutes * 60 * 1000)
        self.usage_timer.start()

    def save_settings(self, new_config: dict[str, Any]) -> None:
        try:
            self._apply_config(new_config, persist=True)
        except Exception as exc:  # noqa: BLE001 - configuration UI boundary.
            self.window.settings_page.show_message(_safe_error(exc), error=True)
        else:
            self.window.settings_page.show_message("Configuración guardada y aplicada.")

    def restore_defaults(self) -> None:
        answer = QMessageBox.question(
            self.window,
            "Restaurar configuración",
            "¿Quieres reemplazar la configuración por los valores predeterminados? "
            "La API key no se modificará.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        defaults = self.config_manager.defaults()
        try:
            self._apply_config(defaults, persist=True)
        except Exception as exc:  # noqa: BLE001 - configuration UI boundary.
            self.window.settings_page.show_message(_safe_error(exc), error=True)
        else:
            self.window.settings_page.show_message(
                "Se restauraron los valores predeterminados."
            )

    def reload_configuration(self) -> None:
        try:
            loaded = self.config_manager.load()
            self._apply_config(loaded, persist=False)
        except Exception as exc:  # noqa: BLE001 - tray action boundary.
            self._notify(
                "No se pudo recargar la configuración",
                _safe_error(exc),
                error=True,
            )
        else:
            self._notify("Configuración recargada", "Los cambios están activos.")

    def _apply_config(self, new_config: dict[str, Any], *, persist: bool) -> None:
        self.config_manager.validate(new_config)
        if self._service_initializing:
            raise ConfigError("Espera a que termine la inicialización de DeepL")
        old_config = self.config
        try:
            self._register_hotkeys(new_config)
        except Exception:
            self._register_hotkeys(old_config)
            raise
        if persist:
            try:
                self.config_manager.save(new_config)
            except Exception:
                self._register_hotkeys(old_config)
                raise
        service_changed = (
            new_config["translation"] != old_config["translation"]
            or new_config["deepl"] != old_config["deepl"]
        )
        self.config = new_config
        self.window.minimize_to_tray = new_config["behavior"]["minimize_to_tray"]
        set_start_with_windows(
            new_config["behavior"]["start_with_windows"], self.root / "app.py"
        )
        if service_changed:
            if self.workflow.busy:
                raise ConfigError(
                    "Hay una traducción activa; vuelve a intentar en unos segundos"
                )
            self._reset_service()
            self._initialize_service()
        else:
            self.workflow.behavior = new_config["behavior"]
        self.window.settings_page.load_config(new_config)
        self._configure_usage_timer()
        self._update_status()

    def _reset_service(self) -> None:
        self.workflow.cancel_pending()
        self.service.close()
        self._build_translation_components(self.config)
        self._quota_blocked = False
        self._last_usage = None

    def _register_hotkeys(self, config: dict[str, Any]) -> None:
        self.hotkeys.register(config["hotkeys"])
        self.tray.hotkeys_action.blockSignals(True)
        self.tray.hotkeys_action.setChecked(True)
        self.tray.hotkeys_action.blockSignals(False)
        self._translation_enabled = True

    def toggle_hotkeys(self, enabled: bool) -> None:
        try:
            self.hotkeys.set_enabled(enabled, self.config["hotkeys"])
        except HotkeyError as exc:
            self.tray.hotkeys_action.blockSignals(True)
            self.tray.hotkeys_action.setChecked(False)
            self.tray.hotkeys_action.blockSignals(False)
            self._notify("Error de hotkey", str(exc), error=True)
            enabled = False
        self._translation_enabled = enabled
        self._update_status()

    def _translation_allowed(self) -> bool:
        return (
            self._translation_enabled
            and not self._quota_blocked
            and self.credentials.get_info().available
        )

    def show_window(self) -> None:
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def _submit(self, worker: ServiceWorker) -> None:
        self._workers.add(worker)

        def release() -> None:
            self._workers.discard(worker)

        worker.signals.finished.connect(release)
        self.thread_pool.start(worker)

    def _update_status(self) -> None:
        timings = self.workflow.last_timings
        checked = self.service.connection_checked_at
        info = self.credentials.get_info()
        self.window.status_page.update_status(
            {
                "provider": "DeepL",
                "connection": self._connection_state,
                "plan": self.service.plan_hint or info.plan_hint,
                "source_language": self.service.source_language,
                "target_language": self.service.target_language,
                "last_latency": (
                    f"{self._last_latency_ms:.1f} ms"
                    if self._last_latency_ms is not None
                    else "—"
                ),
                "connection_checked": (
                    checked.astimezone().strftime("%Y-%m-%d %H:%M:%S")
                    if checked is not None
                    else "—"
                ),
                "hotkeys": "Activos" if self.hotkeys.enabled else "Desactivados",
                "copy_ms": f"{timings.copy_ms:.1f} ms",
                "inference_ms": f"{timings.inference_ms:.1f} ms",
                "paste_ms": f"{timings.paste_ms:.1f} ms",
            }
        )
        self.tray.set_deepl_status(self._connection_state.lower())

    def _notify(self, title: str, message: str, error: bool = False) -> None:
        if self.config["interface"]["show_notifications"]:
            self.tray.notify(title, message, error)
        if error:
            LOGGER.error("%s: %s", title, message)

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        LOGGER.info("Cierre solicitado")
        self.workflow.cancel_pending()
        self.usage_timer.stop()
        self.hotkeys.close()
        self.tray.hide()
        self.window.allow_close = True
        self.window.close()
        finished = self.thread_pool.waitForDone(5000)
        if finished:
            self.service.close()
        else:
            LOGGER.warning(
                "Hay una solicitud en curso; no se realizará ningún pegado al terminar"
            )
        LOGGER.info("Aplicación cerrada")
        self.qt_app.quit()


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Selection Translator con DeepL")
    parser.add_argument("--minimized", action="store_true")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    arguments = parser.parse_args(argv)
    root = _application_root()
    config_manager = ConfigManager(root / "config.json", root / "config.example.json")
    qt_app = QApplication(sys.argv[:1])
    qt_app.setApplicationName("Selection Translator — DeepL")
    qt_app.setQuitOnLastWindowClosed(False)

    try:
        config = config_manager.load()
    except ConfigError as exc:
        answer = QMessageBox.question(
            None,
            "Configuración inválida",
            f"{_safe_error(exc)}\n\nEl archivo no fue modificado. "
            "¿Quieres restaurar ahora los valores predeterminados?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return 2
        config = config_manager.restore_defaults()

    if not QSystemTrayIcon.isSystemTrayAvailable():
        config["behavior"]["minimize_to_tray"] = False
    try:
        controller = ApplicationController(qt_app, root, config_manager, config)
    except Exception as exc:  # noqa: BLE001 - startup shows a safe dialog.
        QMessageBox.critical(None, "No se pudo iniciar", _safe_error(exc))
        return 1
    qt_app.aboutToQuit.connect(controller.shutdown)
    controller.start(force_minimized=arguments.minimized)
    if arguments.smoke_test:
        QTimer.singleShot(750, controller.shutdown)
    return qt_app.exec()


def _application_root() -> Path:
    """Return the writable application directory in source and frozen builds."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _safe_error(error: Exception) -> str:
    message = str(error).replace("\r", " ").replace("\n", " ").strip()
    return message[:500] or error.__class__.__name__
