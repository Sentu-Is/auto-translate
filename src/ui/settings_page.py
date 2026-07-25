from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QPushButton,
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
        self.device_combo = QComboBox()
        self.device_combo.addItem("Auto", "auto")
        self.device_combo.addItem("CPU", "cpu")
        self.device_combo.addItem("CUDA", "cuda")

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
        form.addRow("Dispositivo:", self.device_combo)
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
        blockers = [
            QSignalBlocker(widget)
            for widget in (
                self.primary_hotkey,
                self.restore_hotkey,
                self.device_combo,
                self.select_all,
                self.replace,
                self.preserve_clipboard,
                self.minimize_to_tray,
                self.start_with_windows,
            )
        ]
        self.primary_hotkey.setKeySequence(
            QKeySequence(config["hotkeys"]["translate_selection"])
        )
        self.restore_hotkey.setKeySequence(
            QKeySequence(config["hotkeys"]["restore_original"])
        )
        index = self.device_combo.findData(config["translation"]["device"])
        self.device_combo.setCurrentIndex(max(index, 0))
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
        config["translation"]["device"] = self.device_combo.currentData()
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
