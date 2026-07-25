from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThreadPool
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from src.cache_manager import CacheManager
from src.clipboard_manager import ClipboardManager
from src.config_manager import ConfigError, ConfigManager
from src.glossary_manager import GlossaryError, GlossaryManager
from src.hotkey_manager import HotkeyError, HotkeyManager
from src.logging_setup import configure_logging
from src.selection_workflow import SelectionWorkflow, WorkflowTimings
from src.startup_manager import set_start_with_windows
from src.translation_service import TranslationResult, TranslationService
from src.translation_worker import ServiceWorker, model_load_worker, translation_worker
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
        LOGGER.info("Inicio de Marian Selection Translator")
        self.thread_pool = QThreadPool.globalInstance()
        self._workers: set[ServiceWorker] = set()
        self._model_loading = False
        self._shutting_down = False

        self.clipboard = ClipboardManager()
        self.windows_input = WindowsInput()
        self.cache: CacheManager
        self.glossary: GlossaryManager
        self.service: TranslationService
        self.workflow: SelectionWorkflow
        self._build_translation_components(config)

        self.window = MainWindow(self.paths)
        self.window.settings_page.load_config(config)
        self.window.minimize_to_tray = config["behavior"]["minimize_to_tray"]
        self.tray = TrayController()
        self.hotkeys = HotkeyManager()

        self._connect_ui()
        self.tray.show()
        self._register_hotkeys(config)
        self._update_status("Cargando…")
        self._load_model()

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
        glossary_config = config.get("glossary", {})
        glossary_path = Path(glossary_config.get("path", "glossary.json"))
        if not glossary_path.is_absolute():
            glossary_path = self.root / glossary_path
        self.glossary = GlossaryManager(
            glossary_path, bool(glossary_config.get("enabled", True))
        )
        try:
            self.glossary.load()
        except GlossaryError:
            LOGGER.exception("El glosario se desactivó por un error de carga")
            self.glossary.enabled = False
        self.service = TranslationService(
            config, cache=self.cache, glossary=self.glossary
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
        self.tray.open_requested.connect(self.show_window)
        self.tray.toggle_hotkeys_requested.connect(self.toggle_hotkeys)
        self.tray.reload_requested.connect(self.reload_configuration)
        self.tray.status_requested.connect(self.window.show_status_page)
        self.tray.quit_requested.connect(self.shutdown)
        self.hotkeys.activated.connect(self._hotkey_activated)
        self.window.hidden_to_tray.connect(
            lambda: self._notify(
                "Aplicación en segundo plano",
                "Los hotkeys continúan activos desde la bandeja.",
            )
        )
        self.window.full_close_requested.connect(self.shutdown)

    def start(self, force_minimized: bool = False) -> None:
        if force_minimized or self.config["behavior"]["start_minimized"]:
            self.window.hide()
        else:
            self.window.show()

    def _load_model(self) -> None:
        self._model_loading = True
        self._update_status("Cargando…")
        worker = model_load_worker(self.service)
        worker.signals.succeeded.connect(self._model_loaded)
        worker.signals.failed.connect(self._model_failed)
        worker.signals.finished.connect(self._model_load_finished)
        self._submit(worker)

    def _model_loaded(self, _result: object) -> None:
        self._update_status("Listo")
        self._notify(
            "Modelo listo",
            f"{self.service.model_name} cargado en {self.service.device}.",
        )

    def _model_failed(self, message: str) -> None:
        self._update_status("Error")
        self._notify("Error al cargar el modelo", message, error=True)
        self.window.translator_page.show_error(message)

    def _model_load_finished(self) -> None:
        self._model_loading = False

    def translate_manual(self, text: str) -> None:
        if not self.service.is_ready:
            self.window.translator_page.show_error("El modelo todavía no está listo.")
            return
        worker = translation_worker(self.service, text)
        worker.signals.succeeded.connect(self._manual_translation_ready)
        worker.signals.failed.connect(self.window.translator_page.show_error)
        self._submit(worker)

    def _manual_translation_ready(self, value: object) -> None:
        result = value
        if isinstance(result, TranslationResult):
            self.window.translator_page.show_result(result)
            self._update_status("Listo")

    def copy_translation(self, text: str) -> None:
        try:
            self.clipboard.set_text(text)
            self._notify("Traducción copiada", "El texto está en el portapapeles.")
        except Exception as exc:  # noqa: BLE001 - UI boundary sanitizes failures.
            self._notify("Error de portapapeles", _safe_error(exc), error=True)

    def _hotkey_activated(self, name: str) -> None:
        if not self.service.is_ready:
            self._notify(
                "Modelo no disponible",
                "Espera a que termine la carga del modelo.",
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
        worker.signals.failed.connect(
            lambda message: self._notify("Operación cancelada", message, error=True)
        )
        self._submit(worker)

    def _workflow_succeeded(self, name: str, result: object) -> None:
        if isinstance(result, WorkflowTimings):
            cache_text = " (caché)" if result.cache_hit else ""
            self._notify(
                "Texto traducido",
                f"Inferencia: {result.inference_ms:.1f} ms{cache_text}",
            )
        elif isinstance(result, TranslationResult):
            self._notify(
                "Portapapeles traducido",
                f"Completado en {result.elapsed_ms:.1f} ms.",
            )
        elif name == "restore_original":
            self._notify("Texto restaurado", "Se recuperó el último original.")
        self._update_status("Listo")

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
            "¿Quieres reemplazar la configuración actual por los valores "
            "predeterminados?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        defaults = self.config_manager.defaults()
        try:
            self._apply_config(defaults, persist=True)
        except Exception as exc:  # noqa: BLE001 - configuration UI boundary.
            self.window.settings_page.show_message(_safe_error(exc), error=True)
        else:
            self.window.settings_page.load_config(defaults)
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
            self.window.settings_page.load_config(loaded)
            self._notify("Configuración recargada", "Los cambios están activos.")

    def _apply_config(self, new_config: dict[str, Any], *, persist: bool) -> None:
        self.config_manager.validate(new_config)
        if self._model_loading:
            raise ConfigError(
                "Espera a que termine la carga del modelo antes de aplicar cambios"
            )
        old_config = self.config
        try:
            self._register_hotkeys(new_config)
        except Exception:
            try:
                self._register_hotkeys(old_config)
            except Exception:
                LOGGER.exception("No se pudieron recuperar los hotkeys anteriores")
            raise
        if persist:
            try:
                self.config_manager.save(new_config)
            except Exception:
                self._register_hotkeys(old_config)
                raise

        translation_changed = new_config["translation"] != old_config[
            "translation"
        ] or new_config.get("glossary") != old_config.get("glossary")
        self.config = new_config
        self.window.minimize_to_tray = new_config["behavior"]["minimize_to_tray"]
        try:
            set_start_with_windows(
                new_config["behavior"]["start_with_windows"],
                self.root / "app.py",
            )
        except OSError as exc:
            LOGGER.exception("No se pudo actualizar el inicio con Windows")
            raise ConfigError(f"No se pudo actualizar el inicio con Windows: {exc}")

        if translation_changed:
            if self.workflow.busy:
                raise ConfigError(
                    "Hay una traducción activa; vuelve a intentar en unos segundos"
                )
            self.service.close()
            self._build_translation_components(new_config)
            self._load_model()
        else:
            self.workflow.behavior = new_config["behavior"]
        self.window.settings_page.load_config(new_config)
        self._update_status("Listo" if self.service.is_ready else "Cargando…")

    def _register_hotkeys(self, config: dict[str, Any]) -> None:
        self.hotkeys.register(config["hotkeys"])
        self.tray.hotkeys_action.blockSignals(True)
        self.tray.hotkeys_action.setChecked(True)
        self.tray.hotkeys_action.blockSignals(False)

    def toggle_hotkeys(self, enabled: bool) -> None:
        try:
            self.hotkeys.set_enabled(enabled, self.config["hotkeys"])
        except HotkeyError as exc:
            self.tray.hotkeys_action.blockSignals(True)
            self.tray.hotkeys_action.setChecked(False)
            self.tray.hotkeys_action.blockSignals(False)
            self._notify("Error de hotkey", str(exc), error=True)
        self._update_status("Listo" if self.service.is_ready else "Cargando…")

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

    def _update_status(self, model_status: str) -> None:
        timings = self.workflow.last_timings
        cuda = self.service.cuda_available
        self.window.status_page.update_status(
            {
                "model_status": model_status,
                "model": self.service.model_name,
                "device": self.service.device or "—",
                "cuda": "Sí" if cuda else ("No" if cuda is False else "Comprobando…"),
                "hotkeys": "Activos" if self.hotkeys.enabled else "Desactivados",
                "copy_ms": f"{timings.copy_ms:.1f} ms",
                "inference_ms": f"{timings.inference_ms:.1f} ms",
                "paste_ms": f"{timings.paste_ms:.1f} ms",
            }
        )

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
        self.hotkeys.close()
        self.tray.hide()
        self.window.allow_close = True
        self.window.close()
        finished = self.thread_pool.waitForDone(5000)
        if finished:
            self.service.close()
        else:
            LOGGER.warning(
                "Hay una tarea en curso; los recursos se liberarán al terminar"
            )
        LOGGER.info("Aplicación cerrada")
        self.qt_app.quit()


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Marian Selection Translator")
    parser.add_argument("--minimized", action="store_true")
    arguments = parser.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    config_manager = ConfigManager(root / "config.json", root / "config.example.json")
    qt_app = QApplication(sys.argv[:1])
    qt_app.setApplicationName("Marian Selection Translator")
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
        QMessageBox.critical(
            None,
            "No se pudo iniciar",
            _safe_error(exc),
        )
        return 1
    qt_app.aboutToQuit.connect(controller.shutdown)
    controller.start(force_minimized=arguments.minimized)
    return qt_app.exec()


def _safe_error(error: Exception) -> str:
    message = str(error).replace("\r", " ").replace("\n", " ").strip()
    return message[:500] or error.__class__.__name__
