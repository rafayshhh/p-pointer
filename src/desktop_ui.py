"""Optional PySide6 control center. Provider requests run off the GUI thread."""
import os
import sys
from threading import Event
from PySide6.QtCore import QThread, Signal, QTimer, Qt, QUrl
from PySide6.QtGui import QIcon, QFontDatabase, QImage, QPixmap, QDesktopServices
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                              QLineEdit, QTextEdit, QComboBox, QPushButton, QCheckBox,
                              QLabel, QMessageBox, QListWidget, QFileDialog, QDialog, QSplitter, QInputDialog)
from .ui_settings import ModelSelector, SettingsDialog, CatalogWorker


class Worker(QThread):
    update = Signal(object)
    approval = Signal(object)
    completion_review = Signal(str)
    result = Signal(object)

    def __init__(self, provider, model, instruction, allowed, live, settings=None, resume_id=None, creative=False):
        super().__init__()
        self.config = provider, model, instruction, allowed, live
        self.engine = None
        self.answer = False
        self.review = Event()
        self.stopped = Event()
        self.settings, self.resume_id, self.creative = settings, resume_id, creative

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
            runtime = None
            if self.settings:
                from .runtime import Runtime
                runtime = Runtime(self.settings, creative=self.creative, event=self.update.emit, resume_id=self.resume_id)
            else:
                session = Session(provider, model)
                session.client
            with ActionExecutor(dry_run=not live, max_steps=self.settings.max_actions if self.settings else 100) as executor:
                self.engine = runtime.engine(executor, confirm=self.confirm, event=self.update.emit, verify_outcome=self.verify) if runtime else \
                    TaskEngine(session, executor, [allowed], confirm=self.confirm, event=self.update.emit)
                if self.stopped.is_set():
                    return
                self.result.emit(self.engine.run(instruction))
        except Exception:
            self.update.emit({"text": "Unable to start. Check configuration and dependencies."})

    def verify(self, shot, message):
        self.answer = False
        self.review.clear()
        self.completion_review.emit(message)
        while not self.review.wait(.1):
            if self.stopped.is_set(): return False
        return self.answer and not self.stopped.is_set()


class AudioWorker(QThread):
    text = Signal(str)
    delta = Signal(str)
    def __init__(self, audio, language=None):
        super().__init__()
        self.audio = audio
        self.language = language
    def run(self):
        from .voice import Speech
        try:
            self.text.emit(Speech().transcribe(self.audio, self.language, on_delta=self.delta.emit))
        except Exception:
            self.text.emit("Transcription failed; check OpenAI audio configuration.")
        finally:
            self.audio.close()


class SpeechWorker(QThread):
    def __init__(self, text, local=False):
        super().__init__()
        self.text, self.local = text[:1200], local
        from .voice import AudioPlayer, WindowsSpeech
        self.player = WindowsSpeech() if local else AudioPlayer()
        self.stopped = Event()
    def stop(self):
        self.stopped.set()
        self.player.stop()
    def run(self):
        from .voice import Speech
        try:
            if self.local: self.player.speak(self.text)
            else:
                data = Speech().synthesize(self.text)
                if not self.stopped.is_set(): self.player.play(data)
        except Exception:
            pass  # Speech failure must never terminate desktop safety controls.


class ControlCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        # Offscreen Qt and stripped Windows environments may not enumerate system fonts.
        font_path = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "segoeui.ttf")
        if os.path.isfile(font_path):
            QFontDatabase.addApplicationFont(font_path)
        self.worker = self.audio_worker = self.recorder = None
        from .config import load_settings
        try: self.settings = load_settings()
        except (ValueError, OSError):
            from .config import Settings
            self.settings = Settings()
        self.catalog_worker = self.speech_worker = None
        self.resume_id = None
        self.last_result = None
        self.discard_transcript = False
        self.record_timer = QTimer(self)
        self.record_timer.setSingleShot(True)
        self.record_timer.timeout.connect(self.finish_recording)
        self.vad_timer = QTimer(self)
        self.vad_timer.timeout.connect(self.check_recording)
        self.start_timer = QTimer(self)
        self.start_timer.setSingleShot(True)
        self.setWindowTitle("P-Pointer · Desktop & Creative Agent")
        self.resize(1100, 840)
        self.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "..", "assets", "p-pointer logo.png")))
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(QLabel("P-POINTER  /  CREATIVE DESKTOP"))
        self.status = QLabel("Ready · Microphone off · " + ("Local screenshots enabled" if self.settings.save_screenshots else "Screenshots stay in memory"))
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.provider = QComboBox()
        self.provider.addItems(["gemini", "claude", "openai"])
        self.model = ModelSelector()
        self.model.setPlaceholderText("Model ID (or configured environment default)")
        row.addWidget(self.provider)
        row.addWidget(self.model)
        catalog = QPushButton("Test / Models")
        catalog.clicked.connect(self.load_models)
        row.addWidget(catalog)
        settings_button = QPushButton("Settings")
        settings_button.clicked.connect(self.configure)
        row.addWidget(settings_button)
        layout.addLayout(row)
        self.allowed = QLineEdit()
        self.allowed.setPlaceholderText("Permitted window title, e.g. Adobe Photoshop")
        layout.addWidget(self.allowed)
        self.allowed.setText("; ".join(self.settings.allowed_windows))
        windows = QPushButton("Choose window / launch configured application")
        windows.clicked.connect(self.choose_window)
        layout.addWidget(windows)
        self.native = QCheckBox("Native computer tools (select a compatible model)")
        profile = self.settings.profiles.get(self.settings.selected)
        if profile:
            self.provider.setCurrentText(profile.provider)
            self.model.setText(profile.model)
            self.native.setChecked(profile.mode == "native")
        layout.addWidget(self.native)
        self.chat = QTextEdit()
        self.chat.setReadOnly(True)
        self.preview = QLabel("Screenshot preview appears only after a task observation")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumWidth(260)
        splitter = QSplitter()
        splitter.addWidget(self.chat)
        splitter.addWidget(self.preview)
        layout.addWidget(splitter)
        self.milestones = QLabel("No active plan")
        self.milestones.setWordWrap(True)
        layout.addWidget(self.milestones)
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
        for label, callback in [("Send revision", self.start_task), ("Pause", self.pause), ("Resume", self.resume), ("Stop / Take over", self.stop)]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.voice = QPushButton("Record voice command (OpenAI)")
        self.voice.clicked.connect(self.record)
        layout.addWidget(self.voice)
        voice_row = QHBoxLayout()
        self.microphone = QComboBox()
        self.microphone.addItem("Default microphone", None)
        devices = QPushButton("Refresh microphones")
        devices.clicked.connect(self.load_microphones)
        self.spoken = QCheckBox("AI-generated spoken updates")
        self.spoken.setChecked(self.settings.speak_updates)
        voice_row.addWidget(self.microphone); voice_row.addWidget(devices); voice_row.addWidget(self.spoken)
        layout.addLayout(voice_row)
        controls = QHBoxLayout()
        for label, callback in [("Task history", self.history), ("Verify output", self.verify_output),
                                ("Import asset", self.import_asset), ("Compact controls", self.compact)]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.outputs = QListWidget()
        self.outputs.setMaximumHeight(65)
        self.outputs.itemDoubleClicked.connect(lambda item: QDesktopServices.openUrl(QUrl.fromLocalFile(item.data(Qt.UserRole))))
        layout.addWidget(self.outputs)
        self.setStyleSheet("QWidget {background:#11151c;color:#edf2f7;font:14px 'Segoe UI';} "
                           "QLineEdit,QTextEdit,QComboBox {background:#1b2330;border:1px solid #334155;border-radius:7px;padding:9px;} "
                           "QPushButton {background:#205c54;border:1px solid #337c70;border-radius:7px;padding:11px;} "
                           "QPushButton:disabled {background:#26303c;color:#94a3b8;} QLabel {color:#adccc6;}")

    def start_task(self):
        if self.worker and self.worker.isRunning():
            if self.worker.engine:
                self.worker.engine.revise(self.prompt.toPlainText())
                self.status.setText("Revision queued; the next decision will use a fresh observation.")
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
        from .config import ModelProfile
        settings = self.settings.model_copy(deep=True)
        if not settings.profiles or settings.routing == "single":
            if not model:
                self.status.setText("Select a model before starting.")
                return
            previous = settings.profiles.get(settings.selected)
            if previous and previous.provider == self.provider.currentText() and previous.model == model:
                settings.profiles["interactive"] = previous.model_copy(update={"mode": "native" if self.native.isChecked() else "custom"})
            else:
                settings.profiles["interactive"] = ModelProfile(provider=self.provider.currentText(), model=model,
                    mode="native" if self.native.isChecked() else "custom")
            settings.selected = "interactive"
            settings.authorized_providers = {self.provider.currentText()}
        settings.allowed_windows = [s.strip() for s in self.allowed.text().split(";") if s.strip()]
        self.worker = Worker(self.provider.currentText(), model, instruction, self.allowed.text(), self.live.isChecked(),
                             settings=settings, resume_id=self.resume_id, creative=self.photoshop.isChecked())
        self.resume_id = None
        self.worker.update.connect(self.on_update)
        self.worker.approval.connect(self.approve)
        self.worker.completion_review.connect(self.review_completion)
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
        if event.get("type") == "plan":
            self.milestones.setText(" → ".join(event["plan"]["milestones"]))
        if event.get("type") == "route":
            self.chat.append(f"{event['role']}: {event['provider']} / {event['model']}")
        if event.get("type") == "critique":
            self.chat.append("Visual critique: " + "; ".join(event["report"]["improvements"]))
        if event.get("type") == "observation":
            image = event["image"].convert("RGB")
            data = image.tobytes()
            qimage = QImage(data, image.width, image.height, image.width * 3, QImage.Format_RGB888).copy()
            self.preview.setPixmap(QPixmap.fromImage(qimage).scaled(340, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        text = event.get("text") or event.get("intent")
        if text:
            self.chat.append(text)
            if event.get("type") == "progress": self.speak(text)
        if "usage" in event:
            self.status.setText(f"Running · {event['actions']} actions · {event['usage']['input_tokens'] + event['usage']['output_tokens']} tokens · estimated ${event['usage'].get('estimated_cost_usd', 0):.4f}")

    def approve(self, action):
        self.showNormal()
        self.speak(action.intent + ". Please review this action.")
        answer = QMessageBox.question(self, "Review physical action",
            f"{action.intent}\nExpected: {action.expected_result}\nWindow: {action.target_window}\n\n"
            f"{action.model_dump(exclude_none=True)}\n\nApprove, then restore the target within 5 seconds.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        self.worker.answer = answer == QMessageBox.Yes
        self.showMinimized()
        self.worker.review.set()

    def finished_task(self, result):
        self.last_result = result
        self.status.setText(f"{result.status} · {result.actions} actions")
        self.chat.append(result.message)
        self.speak(result.message)
        self.showNormal()

    def review_completion(self, message):
        self.showNormal()
        self.worker.answer = QMessageBox.question(self, "Verify actual outcome",
            message + "\n\nInspect the application and saved outputs. Does the result fully match your request?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
        self.worker.review.set()

    def choose_window(self):
        from .windows import discover, activate, launch_application
        windows = discover()
        entries = [w.title + f" [{w.handle}]" for w in windows]
        entries += ["Launch: " + name for name in self.settings.applications]
        selected, okay = QInputDialog.getItem(self, "Choose application", "Visible windows and configured applications", entries, 0, False)
        if not okay: return
        try:
            index = entries.index(selected)
            if index < len(windows):
                self.allowed.setText(windows[index].title)
                if not activate(windows[index]): self.status.setText("Windows refused activation; bring the selected window forward manually.")
            else:
                launch_application(selected.removeprefix("Launch: "), self.settings.applications)
                self.status.setText("Application launched; choose its window when ready.")
        except Exception:
            self.status.setText("Application unavailable; check the configured executable path.")

    def pause(self):
        if self.worker and self.worker.engine:
            self.worker.engine.pause()

    def resume(self):
        if self.worker and self.worker.engine:
            self.showMinimized()
            QTimer.singleShot(5000, self.worker.engine.resume)

    def stop(self):
        self.discard_transcript = True
        self.start_timer.stop()
        self.record_timer.stop()
        self.vad_timer.stop()
        if self.recorder:
            self.recorder.stop().close()
            self.recorder = None
            self.voice.setText("Record voice command (OpenAI)")
        self.start_button.setEnabled(True)
        if self.worker:
            self.worker.stop()
        if self.speech_worker: self.speech_worker.stop()

    def record(self):
        from .voice import Recorder
        try:
            if self.recorder is None:
                self.discard_transcript = False
                if self.speech_worker: self.speech_worker.stop()
                self.recorder = Recorder(device=self.microphone.currentData(), vad=self.settings.vad)
                self.recorder.start()
                self.voice.setText("● RECORDING — click to stop")
                self.status.setText("Microphone active · Maximum 30 seconds · Audio sent only after stop")
                self.record_timer.start(30000)
                self.vad_timer.start(100)
            else:
                self.finish_recording()
        except Exception:
            self.status.setText("Microphone unavailable; check sounddevice and Windows microphone permissions.")
            self.recorder = None

    def finish_recording(self):
        if self.recorder is None:
            return
        self.record_timer.stop()
        self.vad_timer.stop()
        audio = self.recorder.stop()
        self.recorder = None
        self.voice.setText("Transcribing… Microphone off")
        self.voice.setEnabled(False)
        self.audio_worker = AudioWorker(audio, self.settings.audio_language or None)
        self.audio_worker.text.connect(self.transcribed)
        self.audio_worker.delta.connect(lambda text: self.status.setText("Transcribing: " + text[-100:]))
        self.audio_worker.start()

    def transcribed(self, text):
        if self.discard_transcript:
            self.voice.setEnabled(True)
            self.voice.setText("Record voice command (OpenAI)")
            return
        from .voice import command
        control = command(text)
        if control == "stop": self.stop()
        elif control == "pause": self.pause()
        elif control == "resume": self.resume()
        elif control == "status": self.chat.append(self.status.text())
        elif control == "start": self.start_task()
        elif control in {"undo", "save", "export"} and self.worker and self.worker.engine:
            try:
                if control == "undo": self.worker.engine.undo_last()
                else: self.worker.engine.revise("User requests: " + text)
            except ValueError as exc: self.chat.append(str(exc))
        else: self.prompt.setPlainText(text)
        self.voice.setEnabled(True)
        self.voice.setText("Record voice command (OpenAI)")
        self.status.setText("Microphone off · Review transcription before starting a task")

    def check_recording(self):
        if self.recorder is not None and not self.recorder.recording: self.finish_recording()

    def load_microphones(self):
        from .voice import Recorder
        try:
            self.microphone.clear()
            self.microphone.addItem("Default microphone", None)
            for index, name in Recorder.devices(): self.microphone.addItem(name, index)
        except Exception:
            self.status.setText("No audio device inventory available.")

    def speak(self, text):
        if not text or not self.spoken.isChecked(): return
        if self.speech_worker and self.speech_worker.isRunning(): return
        self.speech_worker = SpeechWorker(text, local=self.settings.audio_provider == "windows")
        self.speech_worker.start()

    def closeEvent(self, event):
        self.stop()
        if self.recorder:
            self.recorder.stop().close()
            self.recorder = None
        if any(w and w.isRunning() for w in (self.worker, self.audio_worker, self.catalog_worker, self.speech_worker)):
            self.status.setText("Stopping; close again when the current network request returns.")
            event.ignore()
        else:
            event.accept()

    def configure(self):
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() == QDialog.Accepted:
            self.settings = dialog.settings
            self.allowed.setText("; ".join(self.settings.allowed_windows))
            profile = self.settings.profiles.get(self.settings.selected)
            if profile:
                self.provider.setCurrentText(profile.provider)
                self.model.setText(profile.model)
                self.native.setChecked(profile.mode == "native")

    def load_models(self):
        if self.catalog_worker and self.catalog_worker.isRunning(): return
        self.catalog_worker = CatalogWorker(self.provider.currentText())
        self.catalog_worker.result.connect(self.catalog_result)
        self.catalog_worker.start()
        self.status.setText("Testing provider connection without screenshots…")

    def catalog_result(self, result):
        if "error" in result: self.status.setText(result["error"]); return
        current = self.model.text()
        self.model.clear()
        self.model.addItems(result["models"])
        if current: self.model.setText(current)
        self.status.setText("Connected. Model listing does not certify vision/native-tool capabilities.")

    def history(self):
        from .persistence import CheckpointStore
        dialog = QDialog(self)
        dialog.setWindowTitle("Encrypted task history — double-click to prepare fresh-observation resume")
        layout = QVBoxLayout(dialog)
        listing = QListWidget()
        layout.addWidget(listing)
        for record in CheckpointStore().history():
            listing.addItem(f"{record['status']} · {record['actions']} actions · {record['instruction'][:100]}")
            listing.item(listing.count() - 1).setData(Qt.UserRole, record)
        def choose(item):
            record = item.data(Qt.UserRole)
            self.resume_id = record["id"]
            self.prompt.setPlainText(record["instruction"])
            self.settings.persist_history = True
            dialog.accept()
        listing.itemDoubleClicked.connect(choose)
        dialog.resize(720, 360)
        dialog.exec()

    def verify_output(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select output to verify")
        if not path: return
        from .verification import inspect_output
        try:
            evidence = inspect_output(path)
            self.chat.append("Output evidence: " + str(evidence))
            self.outputs.addItem(path)
            self.outputs.item(self.outputs.count() - 1).setData(Qt.UserRole, path)
        except Exception:
            self.status.setText("Output verification failed; file is missing, empty or invalid.")

    def import_asset(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select an asset you have permission to use", filter="Images (*.png *.jpg *.jpeg *.webp)")
        if not path: return
        from .assets import AssetLibrary
        if QMessageBox.question(self, "Asset rights", "Do you own this asset or have permission to use it?") != QMessageBox.Yes: return
        try:
            library = AssetLibrary()
            asset = library.import_file(path, "User confirmed ownership or permission")
            self.prompt.append(library.placement_instruction(asset))
        except Exception:
            self.status.setText("Asset import failed; use a valid image under 50 MB.")

    def compact(self):
        self.panel = QWidget(None, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.panel.setWindowTitle("P-Pointer controls")
        layout = QHBoxLayout(self.panel)
        for label, callback in [("Pause", self.pause), ("Resume", self.resume), ("Stop", self.stop)]:
            button = QPushButton(label); button.clicked.connect(callback); layout.addWidget(button)
        self.panel.show()
        # Exclude this app-owned overlay from Windows capture when supported.
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            api = ctypes.windll.user32
            api.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            if not api.SetWindowDisplayAffinity(int(self.panel.winId()), 0x11):
                self.panel.hide()
                self.status.setText("Capture exclusion unavailable; compact panel hidden to protect observations.")


def launch():
    app = QApplication.instance() or QApplication(sys.argv)
    window = ControlCenter()
    window.show()
    return app.exec()
