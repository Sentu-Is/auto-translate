from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.translation_contracts import TranslationResult


class TranslatorPage(QWidget):
    translate_requested = Signal(str)
    copy_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.original_edit = QTextEdit()
        self.original_edit.setPlaceholderText("Escribe texto en español…")
        self.translation_edit = QTextEdit()
        self.translation_edit.setPlaceholderText("La traducción aparecerá aquí")
        self.translation_edit.setReadOnly(True)

        self.translate_button = QPushButton("Traducir")
        self.copy_button = QPushButton("Copiar traducción")
        self.test_replace_button = QPushButton("Probar reemplazo aquí")
        self.comparison_button = QPushButton("Cargar frase de comparación")
        self.copy_button.setEnabled(False)
        self.test_replace_button.setEnabled(False)

        self.timing_label = QLabel("Tiempo: —")
        self.cache_label = QLabel("Caché: —")
        self.metadata_label = QLabel("Proveedor: —")
        self.error_label = QLabel()
        self.error_label.setStyleSheet("color: #b42318;")
        self.error_label.setWordWrap(True)

        editors = QGridLayout()
        editors.addWidget(_group("Texto original", self.original_edit), 0, 0)
        editors.addWidget(_group("Traducción", self.translation_edit), 0, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.translate_button)
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.test_replace_button)
        buttons.addWidget(self.comparison_button)
        buttons.addStretch()

        layout = QVBoxLayout(self)
        layout.addLayout(editors, 1)
        layout.addLayout(buttons)
        layout.addWidget(self.timing_label)
        layout.addWidget(self.cache_label)
        layout.addWidget(self.metadata_label)
        layout.addWidget(self.error_label)

        self.translate_button.clicked.connect(self._request_translation)
        self.copy_button.clicked.connect(self._request_copy)
        self.test_replace_button.clicked.connect(self._test_replacement)
        self.comparison_button.clicked.connect(self._load_comparison_phrase)

    def _request_translation(self) -> None:
        text = self.original_edit.toPlainText()
        if not text.strip():
            self.show_error("Escribe algún texto para traducir.")
            return
        self.set_busy(True)
        self.error_label.clear()
        self.translate_requested.emit(text)

    def _request_copy(self) -> None:
        text = self.translation_edit.toPlainText()
        if text:
            self.copy_requested.emit(text)

    def _test_replacement(self) -> None:
        translation = self.translation_edit.toPlainText()
        if not translation:
            return
        self.original_edit.selectAll()
        self.original_edit.insertPlainText(translation)
        QMessageBox.information(
            self,
            "Prueba de reemplazo",
            "El campo original se reemplazó localmente. Para probar F8 global, "
            "usa un editor como Bloc de notas.",
        )

    def _load_comparison_phrase(self) -> None:
        self.original_edit.setPlainText(
            "El jugador remueve dos bloques de la parte frontal del auto."
        )

    def set_busy(self, busy: bool) -> None:
        self.translate_button.setEnabled(not busy)
        self.translate_button.setText("Traduciendo…" if busy else "Traducir")

    def show_result(self, result: TranslationResult) -> None:
        self.set_busy(False)
        self.translation_edit.setPlainText(result.text)
        self.timing_label.setText(f"Tiempo: {result.elapsed_ms:.1f} ms")
        self.cache_label.setText(
            "Origen: Caché DeepL" if result.from_cache else "Origen: DeepL API"
        )
        self.cache_label.setToolTip(
            f"{result.characters_sent} caracteres enviados · "
            f"Destino {result.target_language}"
        )
        self.metadata_label.setText(
            f"Proveedor: {'Caché DeepL' if result.from_cache else 'DeepL API'} · "
            f"Caracteres enviados: {result.characters_sent} · "
            f"Destino: {result.target_language}"
        )
        self.copy_button.setEnabled(True)
        self.test_replace_button.setEnabled(True)
        self.error_label.clear()

    def show_error(self, message: str) -> None:
        self.set_busy(False)
        self.error_label.setText(message)


def _group(title: str, widget: QWidget) -> QGroupBox:
    group = QGroupBox(title)
    layout = QVBoxLayout(group)
    layout.addWidget(widget)
    return group
