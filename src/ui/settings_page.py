from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class SettingsPage(QWidget):
    save_requested = Signal(dict)
    restore_defaults_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.primary_hotkey = QKeySequenceEdit()
        self.primary_hotkey.setMaximumSequenceLength(1)
        self.restore_hotkey = QKeySequenceEdit()
        self.restore_hotkey.setMaximumSequenceLength(1)

        self.target_combo = QComboBox()
        self.target_combo.addItem("Inglés estadounidense", "EN-US")
        self.target_combo.addItem("Inglés británico", "EN-GB")
        self.formality_combo = QComboBox()
        self.formality_combo.addItem("Predeterminada", "default")
        self.formality_combo.addItem("Más formal", "more")
        self.formality_combo.addItem("Menos formal", "less")
        self.formality_combo.addItem("Preferir más formal", "prefer_more")
        self.formality_combo.addItem("Preferir menos formal", "prefer_less")
        self.preserve_formatting = QCheckBox("Preservar formato")
        self.use_cache = QCheckBox("Usar caché DeepL")
        self.timeout_spin = QDoubleSpinBox()
        self.timeout_spin.setRange(1, 120)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setDecimals(1)
        self.retry_spin = QSpinBox()
        self.retry_spin.setRange(0, 10)
        self.usage_interval_spin = QSpinBox()
        self.usage_interval_spin.setRange(1, 1440)
        self.usage_interval_spin.setSuffix(" min")

        self.select_all = QCheckBox("Enviar Ctrl+A antes de copiar")
        self.replace = QCheckBox("Reemplazar el texto seleccionado")
        self.preserve_clipboard = QCheckBox(
            "Guardar el contenido de texto anterior del portapapeles"
        )
        self.minimize_to_tray = QCheckBox("Minimizar a la bandeja")
        self.start_with_windows = QCheckBox("Iniciar con Windows")

        form = QFormLayout()
        form.addRow("Hotkey principal:", self.primary_hotkey)
        form.addRow("Hotkey de restauración:", self.restore_hotkey)
        form.addRow("Idioma de destino:", self.target_combo)
        form.addRow("Formalidad:", self.formality_combo)
        form.addRow("", self.preserve_formatting)
        form.addRow("", self.use_cache)
        form.addRow("Timeout de DeepL:", self.timeout_spin)
        form.addRow("Reintentos máximos:", self.retry_spin)
        form.addRow("Actualizar uso cada:", self.usage_interval_spin)
        form.addRow("", self.select_all)
        form.addRow("", self.replace)
        form.addRow("", self.preserve_clipboard)
        form.addRow("", self.minimize_to_tray)
        form.addRow("", self.start_with_windows)

        self.save_button = QPushButton("Guardar cambios")
        self.restore_button = QPushButton("Restaurar valores predeterminados")
        buttons = QHBoxLayout()
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.restore_button)
        buttons.addStretch()
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(buttons)
        layout.addWidget(self.message_label)
        layout.addStretch()

        self.save_button.clicked.connect(self._emit_save)
        self.restore_button.clicked.connect(self.restore_defaults_requested)
        self._config: dict[str, Any] = {}

    def load_config(self, config: dict[str, Any]) -> None:
        self._config = config
        widgets = (
            self.primary_hotkey,
            self.restore_hotkey,
            self.target_combo,
            self.formality_combo,
            self.preserve_formatting,
            self.use_cache,
            self.timeout_spin,
            self.retry_spin,
            self.usage_interval_spin,
            self.select_all,
            self.replace,
            self.preserve_clipboard,
            self.minimize_to_tray,
            self.start_with_windows,
        )
        blockers = [QSignalBlocker(widget) for widget in widgets]
        self.primary_hotkey.setKeySequence(
            QKeySequence(config["hotkeys"]["translate_selection"])
        )
        self.restore_hotkey.setKeySequence(
            QKeySequence(config["hotkeys"]["restore_original"])
        )
        translation = config["translation"]
        self.target_combo.setCurrentIndex(
            max(self.target_combo.findData(translation["target_language"]), 0)
        )
        self.formality_combo.setCurrentIndex(
            max(self.formality_combo.findData(translation["formality"]), 0)
        )
        self.preserve_formatting.setChecked(translation["preserve_formatting"])
        self.use_cache.setChecked(translation["use_cache"])
        self.timeout_spin.setValue(translation["request_timeout_seconds"])
        self.retry_spin.setValue(translation["retry_attempts"])
        self.usage_interval_spin.setValue(config["deepl"]["usage_refresh_minutes"])
        behavior = config["behavior"]
        self.select_all.setChecked(behavior["select_all_before_copy"])
        self.replace.setChecked(behavior["replace_selected_text"])
        self.preserve_clipboard.setChecked(behavior["preserve_original_clipboard"])
        self.minimize_to_tray.setChecked(behavior["minimize_to_tray"])
        self.start_with_windows.setChecked(behavior["start_with_windows"])
        del blockers

    def _emit_save(self) -> None:
        config = _copy_nested(self._config)
        config["hotkeys"]["translate_selection"] = _portable_sequence(
            self.primary_hotkey.keySequence()
        )
        config["hotkeys"]["restore_original"] = _portable_sequence(
            self.restore_hotkey.keySequence()
        )
        translation = config["translation"]
        translation["target_language"] = self.target_combo.currentData()
        translation["formality"] = self.formality_combo.currentData()
        translation["preserve_formatting"] = self.preserve_formatting.isChecked()
        translation["use_cache"] = self.use_cache.isChecked()
        translation["request_timeout_seconds"] = self.timeout_spin.value()
        translation["retry_attempts"] = self.retry_spin.value()
        config["deepl"]["usage_refresh_minutes"] = self.usage_interval_spin.value()
        behavior = config["behavior"]
        behavior["select_all_before_copy"] = self.select_all.isChecked()
        behavior["replace_selected_text"] = self.replace.isChecked()
        behavior["preserve_original_clipboard"] = self.preserve_clipboard.isChecked()
        behavior["minimize_to_tray"] = self.minimize_to_tray.isChecked()
        behavior["start_with_windows"] = self.start_with_windows.isChecked()
        self.save_requested.emit(config)

    def show_message(self, message: str, *, error: bool = False) -> None:
        self.message_label.setStyleSheet(
            "color: #b42318;" if error else "color: #067647;"
        )
        self.message_label.setText(message)


def _portable_sequence(sequence: QKeySequence) -> str:
    return sequence.toString(QKeySequence.SequenceFormat.PortableText)


def _copy_nested(value):
    if isinstance(value, dict):
        return {key: _copy_nested(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy_nested(item) for item in value]
    return value
