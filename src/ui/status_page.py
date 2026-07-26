from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLabel, QVBoxLayout, QWidget


class StatusPage(QWidget):
    def __init__(self, paths: dict[str, Path]) -> None:
        super().__init__()
        self.labels: dict[str, QLabel] = {}
        form = QFormLayout()
        fields = (
            ("provider", "Proveedor"),
            ("connection", "Conexión"),
            ("plan", "Plan aparente"),
            ("source_language", "Idioma de origen"),
            ("target_language", "Idioma de destino"),
            ("last_latency", "Última latencia de DeepL"),
            ("connection_checked", "Última comprobación"),
            ("hotkeys", "Estado de hotkeys"),
            ("copy_ms", "Último tiempo de copia"),
            ("inference_ms", "Último tiempo de traducción"),
            ("paste_ms", "Último tiempo de pegado"),
        )
        for key, title in fields:
            label = QLabel("—")
            self.labels[key] = label
            form.addRow(f"{title}:", label)
        form.addRow("Configuración:", _path_label(paths["config"]))
        form.addRow("Caché:", _path_label(paths["cache"]))
        form.addRow("Logs:", _path_label(paths["logs"]))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addStretch()

    def update_status(self, status: dict[str, Any]) -> None:
        for key, value in status.items():
            label = self.labels.get(key)
            if label is not None:
                label.setText(str(value))


def _path_label(path: Path) -> QLabel:
    label = QLabel(str(path.resolve()))
    label.setTextInteractionFlags(
        label.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse
    )
    label.setWordWrap(True)
    return label
