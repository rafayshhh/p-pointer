"""Offscreen Qt lifecycle/responsiveness tests; no physical desktop control."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import time
import unittest
from unittest.mock import patch, MagicMock
try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    from src.desktop_ui import ControlCenter, Worker
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False


@unittest.skipUnless(QT_AVAILABLE, "Install requirements-desktop.txt for Qt tests")
class UITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_no_capture_or_microphone_on_open(self):
        with patch("src.voice.Recorder.start") as microphone, patch("src.screen.capture_screen") as capture:
            window = ControlCenter()
            self.assertIsNone(window.recorder)
            self.assertIsNone(window.worker)
            self.assertFalse(window.live.isChecked())
            microphone.assert_not_called()
            capture.assert_not_called()
            window.close()

    def test_stop_cancels_delayed_start(self):
        window = ControlCenter()
        window.start_timer.start(1000)
        window.stop()
        self.assertFalse(window.start_timer.isActive())
        window.close()

    def test_stop_discards_recording_without_transcription(self):
        window = ControlCenter()
        recorder = MagicMock()
        window.recorder = recorder
        window.record_timer.start(30000)
        with patch("src.desktop_ui.AudioWorker") as worker:
            window.stop()
            worker.assert_not_called()
        recorder.stop.return_value.close.assert_called_once()
        self.assertIsNone(window.recorder)
        self.assertFalse(window.record_timer.isActive())
        window.close()

    def test_late_transcript_cannot_restart_stopped_task(self):
        window = ControlCenter()
        window.stop()
        with patch.object(window, "start_task") as start:
            window.transcribed("start")
            start.assert_not_called()
        window.close()

    def test_event_loop_runs_while_worker_waits(self):
        ticks = []
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.append(1))
        timer.start(5)
        with patch("src.providers.Session"), patch("src.executor.ActionExecutor") as executor, patch("src.task_engine.TaskEngine") as engine:
            executor.return_value.__enter__.return_value = MagicMock()
            engine.return_value.run.side_effect = lambda _: time.sleep(.2)
            worker = Worker("openai", "test", "task", "Photoshop", False)
            worker.start()
            deadline = time.monotonic() + 3
            while worker.isRunning() and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.002)
            self.assertTrue(worker.wait(1000))
        timer.stop()
        self.assertGreater(len(ticks), 3)


if __name__ == "__main__":
    unittest.main()
