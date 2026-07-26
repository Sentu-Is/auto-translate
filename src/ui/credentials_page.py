from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.credential_manager import CredentialInfo
from src.translation_contracts import ConnectionTestResult, UsageResult


class CredentialsPage(QWidget):
    save_key_requested = Signal(str)
    replace_key_requested = Signal(str)
    delete_key_requested = Signal()
    test_connection_requested = Signal()
    refresh_usage_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("Pega aquí tu API key de DeepL")
        self.masked_label = QLabel("No configurada")
        self.source_label = QLabel("—")
        self.plan_label = QLabel("Desconocido")
        self.connection_label = QLabel("Sin verificar")
        self.connection_time_label = QLabel("—")
        self.credential_message = QLabel(
            "La clave se almacena en el gestor seguro de credenciales de Windows."
        )
        self.credential_message.setWordWrap(True)

        self.save_button = QPushButton("Guardar")
        self.replace_button = QPushButton("Reemplazar")
        self.delete_button = QPushButton("Eliminar")
        self.test_button = QPushButton("Probar conexión")

        credentials_form = QFormLayout()
        credentials_form.addRow("API key:", self.api_key_edit)
        credentials_form.addRow("Clave activa:", self.masked_label)
        credentials_form.addRow("Origen:", self.source_label)
        credentials_form.addRow("Plan aparente:", self.plan_label)
        credentials_form.addRow("Conexión:", self.connection_label)
        credentials_form.addRow("Última comprobación:", self.connection_time_label)
        credential_buttons = QHBoxLayout()
        for button in (
            self.save_button,
            self.replace_button,
            self.delete_button,
            self.test_button,
        ):
            credential_buttons.addWidget(button)
        credential_buttons.addStretch()
        credentials_group = QGroupBox("Credenciales de DeepL")
        credentials_layout = QVBoxLayout(credentials_group)
        credentials_layout.addLayout(credentials_form)
        credentials_layout.addLayout(credential_buttons)
        credentials_layout.addWidget(self.credential_message)

        self.used_label = QLabel("—")
        self.limit_label = QLabel("—")
        self.remaining_label = QLabel("—")
        self.percent_label = QLabel("—")
        self.usage_timestamp_label = QLabel("—")
        self.usage_source_label = QLabel("Sin datos")
        self.usage_progress = QProgressBar()
        self.usage_progress.setRange(0, 100)
        self.usage_progress.setValue(0)
        self.refresh_usage_button = QPushButton("Actualizar uso")
        usage_form = QFormLayout()
        usage_form.addRow("Caracteres usados:", self.used_label)
        usage_form.addRow("Límite:", self.limit_label)
        usage_form.addRow("Restantes:", self.remaining_label)
        usage_form.addRow("Porcentaje:", self.percent_label)
        usage_form.addRow("Origen del valor:", self.usage_source_label)
        usage_form.addRow("Última consulta:", self.usage_timestamp_label)
        usage_group = QGroupBox("Uso mensual")
        usage_layout = QVBoxLayout(usage_group)
        usage_layout.addLayout(usage_form)
        usage_layout.addWidget(self.usage_progress)
        usage_layout.addWidget(self.refresh_usage_button)

        layout = QVBoxLayout(self)
        layout.addWidget(credentials_group)
        layout.addWidget(usage_group)
        layout.addStretch()

        self.save_button.clicked.connect(
            lambda: self._emit_key(self.save_key_requested)
        )
        self.replace_button.clicked.connect(
            lambda: self._emit_key(self.replace_key_requested)
        )
        self.delete_button.clicked.connect(self.delete_key_requested)
        self.test_button.clicked.connect(self.test_connection_requested)
        self.refresh_usage_button.clicked.connect(self.refresh_usage_requested)

    def _emit_key(self, signal: Signal) -> None:
        key = self.api_key_edit.text().strip()
        if not key:
            self.show_message("Ingresa una API key.", error=True)
            return
        signal.emit(key)
        self.api_key_edit.clear()

    def update_credential(self, info: CredentialInfo) -> None:
        self.masked_label.setText(info.masked_key or "No configurada")
        source_names = {
            "environment": "Variable DEEPL_API_KEY",
            "keyring": "Credential Manager",
            "none": "Sin credencial",
        }
        self.source_label.setText(source_names.get(info.source, info.source))
        self.plan_label.setText(info.plan_hint)
        self.replace_button.setEnabled(info.available)
        self.delete_button.setEnabled(info.source == "keyring")
        self.test_button.setEnabled(info.available)
        self.refresh_usage_button.setEnabled(info.available)

    def update_connection(self, result: ConnectionTestResult) -> None:
        self.connection_label.setText("Conectada" if result.success else "Error")
        self.connection_time_label.setText(
            result.checked_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        )
        self.plan_label.setText(result.plan_hint)
        self.show_message(result.message, error=not result.success)

    def update_usage(self, usage: UsageResult) -> None:
        self.used_label.setText(f"{usage.characters_used:,}")
        self.limit_label.setText(
            f"{usage.character_limit:,}"
            if usage.character_limit is not None
            else "No informado"
        )
        self.remaining_label.setText(
            f"{usage.characters_remaining:,}"
            if usage.characters_remaining is not None
            else "No informado"
        )
        if usage.percent_used is None:
            self.percent_label.setText("No informado")
            self.usage_progress.setValue(0)
        else:
            self.percent_label.setText(f"{usage.percent_used:.1f} %")
            self.usage_progress.setValue(round(usage.percent_used))
        self.usage_source_label.setText(
            "Confirmado por DeepL"
            if usage.confirmed
            else f"Estimado (+{usage.estimated_characters_added:,})"
        )
        self.usage_timestamp_label.setText(
            usage.checked_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        )
        colors = {
            "normal": "#067647",
            "warning": "#b54708",
            "critical": "#b42318",
        }
        self.percent_label.setStyleSheet(
            f"color: {colors.get(usage.status, '#000000')};"
        )

    def show_message(self, message: str, *, error: bool = False) -> None:
        self.credential_message.setStyleSheet(
            "color: #b42318;" if error else "color: #067647;"
        )
        self.credential_message.setText(message)

    def set_connection_error(self, message: str) -> None:
        self.connection_label.setText("Error")
        self.show_message(message, error=True)
