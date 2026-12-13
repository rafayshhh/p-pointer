"""Optional PySide6 control center. Provider requests run off the GUI thread."""
import os
import sys
from threading import Event
from PySide6.QtCore import QThread, Signal, QTimer
from PySide6.QtGui import QIcon, QFontDatabase
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                              QLineEdit, QTextEdit, QComboBox, QPushButton, QCheckBox,
                              QLabel, QMessageBox)


class Worker(QThread):
    update = Signal(object)
    approval = Signal(object)
    result = Signal(object)

    def __init__(self, provider, model, instruction, allowed, live):
        super().__init__()
        self.config = provider, model, instruction, allowed, live
        self.engine = None
        self.answer = False
        self.review = Event()
        self.stopped = Event()

    def stop(self):
        self.stopped.set()
        self.review.set()
        if self.engine:
            self.engine.cancel()

    def confirm(self, action):
        self.answer = False
        self.review.clear()
        self.approval.emit(action)
        while not self.review.wait(.1):
            if self.stopped.is_set() or self.engine.executor.aborted:
                return False
        if not self.answer or self.stopped.is_set():
            return False
        # Give the user time to restore the permitted target after reviewing.
        return not self.stopped.wait(5)

    def run(self):
        from .providers import Session
        from .executor import ActionExecutor
        from .task_engine import TaskEngine
        provider, model, instruction, allowed, live = self.config
        try:
            session = Session(provider, model)
            session.client
            with ActionExecutor(dry_run=not live, max_steps=100) as executor:
                self.engine = TaskEngine(session, executor, [allowed], confirm=self.confirm, event=self.update.emit)
                if self.stopped.is_set():
                    return
                self.result.emit(self.engine.run(instruction))
        except Exception:
            self.update.emit({"text": "Unable to start. Check configuration and dependencies."})


class AudioWorker(QThread):
    text = Signal(str)
    def __init__(self, audio):
        super().__init__()
        self.audio = audio
    def run(self):
        from .voice import Speech
        try:
            self.text.emit(Speech().transcribe(self.audio))
        except Exception:
            self.text.emit("Transcription failed; check OpenAI audio configuration.")
        finally:
            self.audio.close()


class ControlCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        # Offscreen Qt and stripped Windows environments may not enumerate system fonts.
        font_path = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "segoeui.ttf")
        if os.path.isfile(font_path):
            QFontDatabase.addApplicationFont(font_path)
        self.worker = self.audio_worker = self.recorder = None
        self.record_timer = QTimer(self)
        self.record_timer.setSingleShot(True)
        self.record_timer.timeout.connect(self.finish_recording)
        self.start_timer = QTimer(self)
        self.start_timer.setSingleShot(True)
        self.setWindowTitle("P-Pointer · Desktop & Creative Agent")
        self.resize(820, 700)
        self.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "..", "assets", "p-pointer logo.png")))
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(QLabel("P-POINTER  /  CREATIVE DESKTOP"))
        self.status = QLabel("Ready · Microphone off · Screenshots stay in memory")
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.provider = QComboBox()
        self.provider.addItems(["gemini", "claude", "openai"])
        self.model = QLineEdit()
        self.model.setPlaceholderText("Model ID (or configured environment default)")
        row.addWidget(self.provider)
        row.addWidget(self.model)
        layout.addLayout(row)
        self.allowed = QLineEdit()
        self.allowed.setPlaceholderText("Permitted window title, e.g. Adobe Photoshop")
        layout.addWidget(self.allowed)
        self.chat = QTextEdit()
        self.chat.setReadOnly(True)
        layout.addWidget(self.chat)
        self.prompt = QTextEdit()
        self.prompt.setPlaceholderText("Describe your task or a revision to the current Photoshop document…")
        self.prompt.setMaximumHeight(120)
        layout.addWidget(self.prompt)
        self.live = QCheckBox("Physical desktop control (requires approval per action)")
        self.photoshop = QCheckBox("Photoshop creative workflow")
        layout.addWidget(self.live)
        layout.addWidget(self.photoshop)
        row = QHBoxLayout()
        self.start_button = QPushButton("Start task")
        self.start_button.clicked.connect(self.start_task)
        row.addWidget(self.start_button)
        for label, callback in [("Pause", self.pause), ("Resume", self.resume), ("Stop / Take over", self.stop)]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.voice = QPushButton("Record voice command (OpenAI)")
        self.voice.clicked.connect(self.record)
        layout.addWidget(self.voice)
        self.setStyleSheet("QWidget {background:#11151c;color:#edf2f7;font:14px 'Segoe UI';} "
                           "QLineEdit,QTextEdit,QComboBox {background:#1b2330;border:1px solid #334155;border-radius:7px;padding:9px;} "
                           "QPushButton {background:#205c54;border:1px solid #337c70;border-radius:7px;padding:11px;} "
                           "QPushButton:disabled {background:#26303c;color:#94a3b8;} QLabel {color:#adccc6;}")

    def start_task(self):
        if self.worker and self.worker.isRunning():
            return
        if not self.prompt.toPlainText().strip() or not self.allowed.text().strip():
            self.status.setText("Enter an instruction and a permitted window title.")
            return
        from .photoshop import WORKFLOW
        instruction = self.prompt.toPlainText()
        if self.photoshop.isChecked():
            instruction += "\n" + WORKFLOW
        env = {"gemini": "GEMINI_MODEL", "openai": "OPENAI_MODEL", "claude": "ANTHROPIC_MODEL"}[self.provider.currentText()]
        model = self.model.text().strip() or os.getenv(env) or ("gemini-4-hydrogen" if self.provider.currentText() == "gemini" else None)
        self.worker = Worker(self.provider.currentText(), model, instruction, self.allowed.text(), self.live.isChecked())
        self.worker.update.connect(self.on_update)
        self.worker.approval.connect(self.approve)
        self.worker.result.connect(self.finished_task)
        self.worker.finished.connect(lambda: self.start_button.setEnabled(True))
        self.start_button.setEnabled(False)
        self.chat.append("Task submitted. Restore the permitted application within 5 seconds.")
        self.showMinimized()
        try:
            self.start_timer.timeout.disconnect()
        except RuntimeError:
            pass
        self.start_timer.timeout.connect(self.worker.start)
        self.start_timer.start(5000)

    def on_update(self, event):
        text = event.get("text") or event.get("intent")
        if text:
            self.chat.append(text)
        if "usage" in event:
            self.status.setText(f"Running · {event['actions']} actions · {event['usage']['input_tokens'] + event['usage']['output_tokens']} tokens")

    def approve(self, action):
        self.showNormal()
        answer = QMessageBox.question(self, "Review physical action",
            f"{action.intent}\nExpected: {action.expected_result}\nWindow: {action.target_window}\n\n"
            f"{action.model_dump(exclude_none=True)}\n\nApprove, then restore the target within 5 seconds.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        self.worker.answer = answer == QMessageBox.Yes
        self.showMinimized()
        self.worker.review.set()

    def finished_task(self, result):
        self.status.setText(f"{result.status} · {result.actions} actions")
        self.chat.append(result.message)
        self.showNormal()

    def pause(self):
        if self.worker and self.worker.engine:
            self.worker.engine.pause()

    def resume(self):
        if self.worker and self.worker.engine:
            self.showMinimized()
            QTimer.singleShot(5000, self.worker.engine.resume)

    def stop(self):
        self.start_timer.stop()
        self.start_button.setEnabled(True)
        if self.worker:
            self.worker.stop()

    def record(self):
        from .voice import Recorder
        try:
            if self.recorder is None:
                self.recorder = Recorder()
                self.recorder.start()
                self.voice.setText("● RECORDING — click to stop")
                self.status.setText("Microphone active · Maximum 30 seconds · Audio sent only after stop")
                self.record_timer.start(30000)
            else:
                self.finish_recording()
        except Exception:
            self.status.setText("Microphone unavailable; check sounddevice and Windows microphone permissions.")
            self.recorder = None

    def finish_recording(self):
        if self.recorder is None:
            return
        self.record_timer.stop()
        audio = self.recorder.stop()
        self.recorder = None
        self.voice.setText("Transcribing… Microphone off")
        self.voice.setEnabled(False)
        self.audio_worker = AudioWorker(audio)
        self.audio_worker.text.connect(self.transcribed)
        self.audio_worker.start()

    def transcribed(self, text):
        from .voice import command
        control = command(text)
        if control == "stop": self.stop()
        elif control == "pause": self.pause()
        elif control == "resume": self.resume()
        elif control == "status": self.chat.append(self.status.text())
        else: self.prompt.setPlainText(text)
        self.voice.setEnabled(True)
        self.voice.setText("Record voice command (OpenAI)")
        self.status.setText("Microphone off · Review transcription before starting a task")

    def closeEvent(self, event):
        self.stop()
        if self.recorder:
            self.recorder.stop().close()
            self.recorder = None
        if any(w and w.isRunning() for w in (self.worker, self.audio_worker)):
            self.status.setText("Stopping; close again when the current network request returns.")
            event.ignore()
        else:
            event.accept()


def launch():
    app = QApplication.instance() or QApplication(sys.argv)
    window = ControlCenter()
    window.show()
    return app.exec()
