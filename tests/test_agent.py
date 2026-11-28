"""Unit tests for src/agent.py."""

import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from src.agent import (
    DEFAULT_MODEL,
    get_api_key,
    get_default_model,
    request_action,
    ComputerUseSession,
)


class TestAgentConfigAndSession(unittest.TestCase):
    """Tests for agent environment config, Interactions API parsing, and multi-turn feedback."""

    def test_get_api_key_sanitization(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": '  "AIzaSyRealApiKey123" \n '}):
            self.assertEqual(get_api_key(), "AIzaSyRealApiKey123")

    def test_get_api_key_missing_and_placeholder_raise(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                get_api_key()
        with patch.dict(os.environ, {"GEMINI_API_KEY": "your_gemini_api_key_here"}):
            with self.assertRaises(ValueError):
                get_api_key()

    def test_default_model_and_empty_env_fallback(self):
        with patch.dict(os.environ, {"GEMINI_MODEL": ""}):
            self.assertEqual(get_default_model(), DEFAULT_MODEL)
        with patch.dict(os.environ, {"GEMINI_MODEL": "gemini-4-argon"}):
            self.assertEqual(get_default_model(), "gemini-4-argon")

    def test_request_action_file_validation(self):
        with self.assertRaises(FileNotFoundError):
            request_action("non_existent_file.png", "instruction")

        with tempfile.TemporaryDirectory() as tmpdir:
            empty_file = os.path.join(tmpdir, "empty.png")
            with open(empty_file, "wb"):
                pass
            with self.assertRaises(ValueError):
                request_action(empty_file, "instruction")

    def test_request_action_parses_interactions_steps(self):
        mock_client = MagicMock()
        mock_interaction = SimpleNamespace(
            id="int_123",
            status="requires_action",
            errors=None,
            output_text=None,
            steps=[
                SimpleNamespace(
                    type="model_output",
                    content=[SimpleNamespace(type="text", text="Clicking Start button.")],
                ),
                SimpleNamespace(
                    type="function_call",
                    id="call_abc",
                    name="click",
                    arguments={"x": 500, "y": 300, "intent": "Open Start menu"},
                ),
            ],
        )
        mock_client.interactions.create.return_value = mock_interaction

        with tempfile.TemporaryDirectory() as tmpdir:
            temp_img = os.path.join(tmpdir, "shot.png")
            with open(temp_img, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\nFAKEPNGDATA")

            result = request_action(
                screenshot_path=temp_img,
                instruction="click start",
                client=mock_client,
            )

            self.assertEqual(result["interaction_id"], "int_123")
            self.assertEqual(result["status"], "requires_action")
            self.assertEqual(result["text"], "Clicking Start button.")
            self.assertEqual(len(result["actions"]), 1)
            self.assertEqual(result["actions"][0]["id"], "call_abc")
            self.assertEqual(result["actions"][0]["name"], "click")
            self.assertEqual(result["actions"][0]["args"]["x"], 500)

    def test_session_multi_turn_send_function_results(self):
        mock_client = MagicMock()
        turn1 = SimpleNamespace(
            id="int_turn1",
            status="requires_action",
            errors=None,
            output_text=None,
            steps=[
                SimpleNamespace(
                    type="function_call",
                    id="call_1",
                    name="click",
                    arguments={"x": 100, "y": 200},
                )
            ],
        )
        turn2 = SimpleNamespace(
            id="int_turn2",
            status="completed",
            errors=None,
            output_text="Task complete.",
            steps=[],
        )
        mock_client.interactions.create.side_effect = [turn1, turn2]

        session = ComputerUseSession(client=mock_client)
        res1 = session.start(instruction="Do task", screenshot_bytes=b"png1")
        self.assertEqual(res1["interaction_id"], "int_turn1")

        res2 = session.send_function_results(
            action_results=[
                {
                    "call_id": "call_1",
                    "name": "click",
                    "result": {"status": "executed", "safety_acknowledgement": True},
                }
            ],
            screenshot_bytes=b"png2",
        )
        self.assertEqual(res2["interaction_id"], "int_turn2")
        self.assertEqual(res2["text"], "Task complete.")

        second_call_kwargs = mock_client.interactions.create.call_args_list[1].kwargs
        self.assertEqual(second_call_kwargs["previous_interaction_id"], "int_turn1")
        sent_step = second_call_kwargs["input"][0]
        self.assertEqual(sent_step["type"], "function_result")
        self.assertEqual(sent_step["call_id"], "call_1")
        payload = json.loads(sent_step["result"][0]["text"])
        self.assertTrue(payload["safety_acknowledgement"])
        self.assertEqual(sent_step["result"][1]["mime_type"], "image/png")


if __name__ == "__main__":
    unittest.main()
