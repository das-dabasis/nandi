"""Modal password gate shown before Nandi creates its main window."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QColor
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QApplication, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from ..password import PasswordStore


class PasswordDialog(QDialog):
    def __init__(self, store: PasswordStore) -> None:
        super().__init__()
        self.store = store
        self.setWindowTitle("Set Password" if not store.is_set() else "Unlock Nandi")
        self.setFixedWidth(320)
        self.setModal(True)
        self.setStyleSheet("QDialog { background: #111b1b; color: #e5f1ec; }"
                           "QLabel { color: #e5f1ec; }"
                           "QLineEdit { background: #1c2c29; color: #e5f1ec; padding: 7px; border: 1px solid #3d5950; }"
                           "QPushButton { background: #347c68; color: #e5f1ec; padding: 8px; border: 0; }")
        layout = QVBoxLayout(self)
        self.orb = QQuickWidget(self)
        self.orb.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.orb.setClearColor(QColor("transparent"))
        self.orb.setFixedSize(196, 196)
        self.orb.setSource(QUrl.fromLocalFile(str(Path(__file__).resolve().parent / "qml" / "Orb.qml")))
        if self.orb.rootObject() is not None:
            self.orb.rootObject().setProperty("compact", True)
            self.orb.rootObject().setProperty("canStart", False)
        layout.addWidget(self.orb, alignment=Qt.AlignmentFlag.AlignHCenter)
        form = QFormLayout()
        self.password_input = QLineEdit()
        self.password_input.setObjectName("passwordInput")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Password", self.password_input)
        layout.addLayout(form)
        self.message = QLabel("")
        self.message.setObjectName("passwordMessage")
        self.message.setStyleSheet("color: #ef9b8c;")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        button = QPushButton("Set Password" if not store.is_set() else "Unlock")
        button.setObjectName("passwordSubmit")
        button.clicked.connect(self.submit)
        self.password_input.returnPressed.connect(self.submit)
        layout.addWidget(button)
        self.password_input.setFocus()

    def submit(self) -> None:
        try:
            if not self.store.is_set():
                self.store.save(self.password_input.text())
            elif not self.store.matches(self.password_input.text()):
                self.message.setText("Incorrect password")
                self.password_input.clear()
                self.password_input.setFocus()
                return
        except (OSError, ValueError) as exc:
            self.message.setText(str(exc))
            return
        self.accept()


def unlock_nandi(store: PasswordStore) -> bool:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("Nandi")
    app.setOrganizationName("Nandi")
    return PasswordDialog(store).exec() == QDialog.DialogCode.Accepted


def unlock_genie(store: PasswordStore) -> bool:
    """Compatibility alias for callers from the former application name."""
    return unlock_nandi(store)
