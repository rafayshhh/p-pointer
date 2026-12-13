"""Unit tests for main.py CLI and closed-loop orchestrator."""

import unittest
from unittest.mock import MagicMock
from PIL import Image
from main import run_agent_loop


class TestMainAgentLoop(unittest.TestCase):
    """Tests for end-to-end Observe -> Reason -> Act -> Observe loop."""

    def _fake_capture(self, output_path=None):
        return {
            "path": output_path,
            "image": Image.new("RGB", (64, 64), color=(10, 20, 30)),
            "image_size": (1920, 1080),
            "logical_size": (1920, 1080),
            "scale_factors": (1.0, 1.0),
        }

    def test_dry_run_stops_after_single_simulated_turn(self):
        mock_session = MagicMock()
        mock_session.interaction_id = "int_dry"
        mock_session.start.return_value = {
            "text": "Clicking target.",
            "actions": [{"id": "c1", "name": "click", "args": {"x": 500, "y": 500}}],
            "interaction_id": "int_dry",
            "status": "requires_action",
            "errors": None,
        }

        summary = run_agent_loop(
            instruction="Click center",
            dry_run=True,
            max_steps=5,
            log_dir=None,
            session_factory=lambda **kw: mock_session,
            capture_fn=self._fake_capture,
        )

        self.assertEqual(summary["status"], "dry_run_complete")
        self.assertEqual(summary["steps_executed"], 1)
        mock_session.send_function_results.assert_not_called()

    def test_live_multi_turn_loop_completes_cleanly(self):
        mock_session = MagicMock()
        mock_session.interaction_id = "int_live_1"
        mock_session.start.return_value = {
            "text": "Step 1: pressing Enter.",
            "actions": [{"id": "c1", "name": "press_key", "args": {"key": "Return"}}],
            "interaction_id": "int_live_1",
            "status": "requires_action",
            "errors": None,
        }
        mock_session.send_function_results.return_value = {
            "text": "All done!",
            "actions": [],
            "interaction_id": "int_live_2",
            "status": "completed",
            "errors": None,
        }

        mock_executor = MagicMock()
        mock_executor.__enter__.return_value = mock_executor
        mock_executor.step_count = 1
        mock_executor.aborted = False
        mock_executor.execute_single_action.return_value = {
            "status": "executed",
            "action": "press_key",
        }

        summary = run_agent_loop(
            instruction="Press Return",
            dry_run=False,
            auto_approve=True,
            max_steps=5,
            delay=0.0,
            log_dir=None,
            session_factory=lambda **kw: mock_session,
            capture_fn=self._fake_capture,
            executor_factory=lambda **kw: mock_executor,
        )

        self.assertEqual(summary["status"], "partially_completed")
        self.assertEqual(summary["steps_executed"], 1)
        self.assertEqual(summary["final_text"], "All done!")
        mock_session.send_function_results.assert_called_once()


if __name__ == "__main__":
    unittest.main()
