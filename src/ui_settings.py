"""Qt settings and connection tools. Secrets are saved only to the OS vault."""
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QComboBox, QPushButton, QPlainTextEdit, QMessageBox)
from .config import Settings, save_settings


class ModelSelector(QComboBox):
    def __init__(self):
        super().__init__()
        self.setEditable(True)
    def text(self): return self.currentText()
    def setText(self, text): self.setEditText(text)
    def setPlaceholderText(self, text): self.lineEdit().setPlaceholderText(text)


class CatalogWorker(QThread):
    result = Signal(object)
    def __init__(self, provider):
        super().__init__()
        self.provider = provider
    def run(self):
        from .providers import Session
        try:
            models = Session(self.provider, "catalog-only").models()
            self.result.emit({"models": models})
        except Exception:
            self.result.emit({"error": "Connection failed. Check credentials, network and provider permissions."})


class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("P-Pointer settings & privacy")
        self.resize(760, 680)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("API credentials — stored in Windows Credential Manager; never in settings JSON"))
        row = QHBoxLayout()
        self.provider = QComboBox()
        self.provider.addItems(["gemini", "claude", "openai"])
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("New API key (leave blank to preserve existing key)")
        save_key = QPushButton("Store key")
        save_key.clicked.connect(self.store_key)
        row.addWidget(self.provider); row.addWidget(self.key); row.addWidget(save_key)
        layout.addLayout(row)
        layout.addWidget(QLabel("Model profiles, per-role routing, consent, budgets and privacy (validated JSON).\n"
            "authorized_providers explicitly permits task/screenshot transmission to those providers.\n"
            "persist_history enables local encrypted goals/checkpoints; save_screenshots saves private PNGs."))
        self.editor = QPlainTextEdit(settings.model_dump_json(indent=2))
        layout.addWidget(self.editor)
        self.error = QLabel("")
        layout.addWidget(self.error)
        save = QPushButton("Validate and save settings")
        save.clicked.connect(self.save)
        layout.addWidget(save)

    def store_key(self):
        from .credentials import save_key
        try:
            save_key(self.provider.currentText(), self.key.text())
            self.key.clear()
            self.error.setText("Stored securely in Windows Credential Manager.")
        except Exception:
            self.error.setText("Could not store key. Windows Credential Manager must be available.")

    def save(self):
        try:
            candidate = Settings.model_validate_json(self.editor.toPlainText())
            save_settings(candidate)
            self.settings = candidate
            self.accept()
        except Exception:
            self.error.setText("Invalid settings. Check profile references, allowed fields and positive budgets.")
