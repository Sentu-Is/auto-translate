from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon


class TrayController(QObject):
    open_requested = Signal()
    toggle_hotkeys_requested = Signal(bool)
    reload_requested = Signal()
    status_requested = Signal()
    quit_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        icon = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray = QSystemTrayIcon(icon)
        self.tray.setToolTip("Marian Selection Translator")
        menu = QMenu()
        self.open_action = menu.addAction("Abrir ventana")
        self.hotkeys_action = menu.addAction("Hotkeys activos")
        self.hotkeys_action.setCheckable(True)
        self.hotkeys_action.setChecked(True)
        self.reload_action = menu.addAction("Recargar configuración")
        self.status_action = menu.addAction("Mostrar estado")
        menu.addSeparator()
        self.quit_action = menu.addAction("Salir completamente")
        self.tray.setContextMenu(menu)

        self.open_action.triggered.connect(self.open_requested)
        self.hotkeys_action.toggled.connect(self.toggle_hotkeys_requested)
        self.reload_action.triggered.connect(self.reload_requested)
        self.status_action.triggered.connect(self.status_requested)
        self.quit_action.triggered.connect(self.quit_requested)
        self.tray.activated.connect(self._activated)

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_requested.emit()

    def show(self) -> None:
        self.tray.show()

    def notify(self, title: str, message: str, error: bool = False) -> None:
        icon = (
            QSystemTrayIcon.MessageIcon.Critical
            if error
            else QSystemTrayIcon.MessageIcon.Information
        )
        self.tray.showMessage(title, message, icon, 4000)

    def hide(self) -> None:
        self.tray.hide()
