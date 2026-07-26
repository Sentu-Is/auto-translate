from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from src.ui.credentials_page import CredentialsPage
from src.ui.settings_page import SettingsPage
from src.ui.status_page import StatusPage
from src.ui.translator_page import TranslatorPage


class MainWindow(QMainWindow):
    hidden_to_tray = Signal()
    full_close_requested = Signal()

    def __init__(self, paths: dict[str, Path]) -> None:
        super().__init__()
        self.setWindowTitle("Selection Translator — DeepL")
        self.resize(920, 620)
        self.setMinimumSize(760, 500)
        self.minimize_to_tray = True
        self.allow_close = False

        self.navigation = QListWidget()
        self.navigation.setFixedWidth(155)
        self.navigation.addItem(QListWidgetItem("Traductor"))
        self.navigation.addItem(QListWidgetItem("Configuración"))
        self.navigation.addItem(QListWidgetItem("DeepL"))
        self.navigation.addItem(QListWidgetItem("Estado"))

        self.pages = QStackedWidget()
        self.translator_page = TranslatorPage()
        self.settings_page = SettingsPage()
        self.credentials_page = CredentialsPage()
        self.status_page = StatusPage(paths)
        self.pages.addWidget(self.translator_page)
        self.pages.addWidget(self.settings_page)
        self.pages.addWidget(self.credentials_page)
        self.pages.addWidget(self.status_page)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.addWidget(self.navigation)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.navigation.setCurrentRow(0)

    def show_status_page(self) -> None:
        self.navigation.setCurrentRow(3)
        self._show_and_activate()

    def show_credentials_page(self) -> None:
        self.navigation.setCurrentRow(2)
        self._show_and_activate()

    def _show_and_activate(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.minimize_to_tray and not self.allow_close:
            event.ignore()
            self.hide()
            self.hidden_to_tray.emit()
        elif not self.allow_close:
            event.ignore()
            self.full_close_requested.emit()
        else:
            event.accept()
