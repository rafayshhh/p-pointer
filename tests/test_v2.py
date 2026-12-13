"""Offline contract/safety tests. These do not prove physical desktop operation."""
import io
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch
from PIL import Image
from pydantic import ValidationError
from src.actions import DesktopAction
from src.providers import Session, Reply, Usage, ProviderError
from src.task_engine import TaskEngine, Budget
from src.windows import Window
from src.voice import command, Speech, Recorder
from src.executor import ActionExecutor, extract_coordinates


def params(**changes):
    return dict(action="click", intent="Select canvas", expected_result="Canvas selected",
                target_window="Photoshop", x=500, y=300, **changes)


class SchemaTests(unittest.TestCase):
    def test_invalid_inputs(self):
        for changes in [{"x": -1}, {"x": True}, {"x": float("nan")}, {"x": "20"},
                        {"y": None}, {"action": "shell"}, {"extra": "ignored?"},
                        {"intent": ""}, {"target_window": ""}, {"action": "type"}]:
            data = params()
            data.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                DesktopAction.model_validate(data)

    def test_no_center_fallback(self):
        for data in [{}, {"point": [1]}, {"x": "bad", "y": "bad"}]:
            with self.assertRaises(ValueError):
                extract_coordinates(data)

    def test_scroll_translation(self):
        data = params()
        data.update(action="scroll", direction="left", amount=4)
        self.assertEqual(DesktopAction(**data).executor_action()["args"]["magnitude_in_pixels"], 400)


class ProviderTests(unittest.TestCase):
    def test_openai_round_trip(self):
        client = MagicMock()
        call = NS(type="function_call", call_id="call1", name="desktop_action", arguments=json.dumps(params()))
        client.responses.create.side_effect = [
            NS(id="r1", output=[call], output_text="Selecting canvas", usage=NS(input_tokens=10, output_tokens=5)),
            NS(id="r2", output=[], output_text="Check result", usage=NS(input_tokens=12, output_tokens=2))]
        session = Session("openai", "account-model", client=client)
        result = session.start("Select canvas", b"png")
        self.assertEqual(result.calls[0][0], "call1")
        session.submit([{"id": "call1", "result": {"status": "executed"}}], b"next-png")
        request = client.responses.create.call_args.kwargs
        self.assertEqual(request["previous_response_id"], "r1")
        self.assertEqual(request["input"][0]["call_id"], "call1")
        self.assertEqual(session.usage.input_tokens, 22)

    def test_claude_round_trip(self):
        client = MagicMock()
        call = MagicMock(type="tool_use", id="c1", input=params())
        call.name = "desktop_action"
        call.model_dump.return_value = {"type": "tool_use", "id": "c1", "name": "desktop_action", "input": params()}
        client.messages.create.return_value = NS(id="m1", content=[call], usage=NS(input_tokens=10, output_tokens=4))
        session = Session("claude", "account-model", client=client)
        self.assertEqual(session.start("Select", b"png").calls[0][0], "c1")
        session.submit([{"id": "c1", "result": {"status": "executed"}}], b"png2")
        self.assertEqual(client.messages.create.call_args.kwargs["messages"][2]["content"][0]["tool_use_id"], "c1")
        self.assertFalse(any(b["type"] == "image" for b in session.history[0]["content"]))

    def test_gemini_round_trip(self):
        client = MagicMock()
        client.interactions.create.return_value = NS(id="g1", steps=[NS(type="function_call", id="c1", name="desktop_action", arguments=params())], output_text="", usage=None)
        session = Session("gemini", "account-model", client=client)
        self.assertEqual(session.start("Select", b"png").calls[0][0], "c1")
        session.submit([{"id": "c1", "result": {"status": "executed"}}], b"png2")
        self.assertEqual(client.interactions.create.call_args.kwargs["previous_interaction_id"], "g1")

    def test_errors_redacted_and_cancelled(self):
        client = MagicMock()
        client.responses.create.side_effect = RuntimeError("sk-private prompt secret screenshot")
        session = Session("openai", "model", client=client)
        with self.assertRaises(ProviderError) as error:
            session.start("private", b"png")
        self.assertNotIn("private", str(error.exception))
        session.cancel()
        with self.assertRaises(ProviderError):
            session.start("task", b"png")
        self.assertEqual(client.responses.create.call_count, 1)

    def test_retry_bounded(self):
        client = MagicMock()
        error = RuntimeError("secret")
        error.status_code = 429
        client.responses.create.side_effect = error
        session = Session("openai", "model", client=client)
        with patch.object(session.cancelled, "wait", return_value=False):
            with self.assertRaises(ProviderError):
                session.start("task", b"png")
        self.assertEqual(client.responses.create.call_count, 3)

    def test_context_budget_stops_before_next_request(self):
        client = MagicMock()
        client.responses.create.return_value = NS(id="r1", output=[], output_text="", usage=None)
        session = Session("openai", "model", client=client, max_context_turns=1)
        session.start("task", b"png")
        with self.assertRaises(ProviderError):
            session.submit([], b"png")
        self.assertEqual(client.responses.create.call_count, 1)


class EngineTests(unittest.TestCase):
    def setup_engine(self, replies, **kwargs):
        provider = MagicMock()
        provider.usage = Usage()
        provider.start.return_value = replies[0]
        provider.submit.side_effect = replies[1:]
        executor = MagicMock(dry_run=False, aborted=False)
        executor.execute_single_action.return_value = {"status": "executed"}
        shot = {"image": Image.new("RGB", (64, 64)), "logical_size": (1920, 1080)}
        capture = MagicMock(return_value=shot)
        engine = TaskEngine(provider, executor, ["Photoshop"], capture=capture,
                            window=lambda: Window(1, "Photoshop", 2),
                            verify_window=kwargs.pop("verify_window", lambda w: True),
                            verify_target=kwargs.pop("verify_target", lambda w, p: True),
                            confirm=lambda a: True, **kwargs)
        return engine, provider, executor, capture

    def test_no_actions_is_not_success(self):
        engine, _, executor, _ = self.setup_engine([Reply("Done")])
        self.assertEqual(engine.run("task").status, "blocked")
        executor.execute_single_action.assert_not_called()

    def test_post_action_capture_even_at_budget(self):
        engine, provider, executor, capture = self.setup_engine([Reply(calls=[("c1", DesktopAction(**params()))])], budget=Budget(actions=1))
        self.assertEqual(engine.run("task").status, "partially_completed")
        self.assertEqual(capture.call_count, 2)
        provider.submit.assert_not_called()
        executor.release_inputs.assert_called()

    def test_foreground_change_blocks_input(self):
        valid = iter([True, False])
        engine, _, executor, _ = self.setup_engine([Reply(calls=[("c1", DesktopAction(**params()))])], verify_window=lambda w: next(valid))
        self.assertEqual(engine.run("task").status, "blocked")
        executor.execute_single_action.assert_not_called()

    def test_batches_rejected(self):
        call = ("c1", DesktopAction(**params()))
        engine, _, executor, _ = self.setup_engine([Reply(calls=[call, call])])
        self.assertEqual(engine.run("task").status, "blocked")
        executor.execute_single_action.assert_not_called()

    def test_pointer_outside_target_blocks(self):
        engine, _, executor, _ = self.setup_engine([Reply(calls=[("c1", DesktopAction(**params()))])], verify_target=lambda w, p: False)
        self.assertEqual(engine.run("task").status, "blocked")
        executor.execute_single_action.assert_not_called()

    def test_external_evidence_required(self):
        engine, _, _, _ = self.setup_engine([Reply("Verified file")], verify_outcome=lambda shot, text: True)
        self.assertEqual(engine.run("task").status, "completed")

    def test_cancel_no_actuation(self):
        engine, provider, executor, _ = self.setup_engine([Reply(calls=[("c1", DesktopAction(**params()))])])
        engine.cancel()
        self.assertEqual(engine.run("task").status, "cancelled")
        executor.execute_single_action.assert_not_called()
        provider.start.assert_not_called()

    def test_token_budget_blocks_action(self):
        engine, provider, executor, _ = self.setup_engine([Reply(calls=[("c1", DesktopAction(**params()))])], budget=Budget(tokens=10))
        provider.usage = Usage(input_tokens=10)
        self.assertEqual(engine.run("task").status, "partially_completed")
        executor.execute_single_action.assert_not_called()

    def test_pause_resume_replans_instead_of_replaying(self):
        from threading import Thread
        import time
        engine, provider, executor, capture = self.setup_engine([
            Reply(calls=[("c1", DesktopAction(**params()))]), Reply("Review current state")])
        engine.pause()
        task = Thread(target=lambda: engine.run("task"))
        task.start()
        deadline = time.monotonic() + 2
        while not provider.start.called and time.monotonic() < deadline:
            time.sleep(.005)
        engine.resume()
        task.join(2)
        self.assertFalse(task.is_alive())
        executor.execute_single_action.assert_not_called()
        self.assertEqual(capture.call_count, 2)
        self.assertEqual(provider.submit.call_args.args[0][0]["result"]["status"], "not_executed")

    def test_nonfinite_budget_rejected(self):
        with self.assertRaises(ValueError):
            Budget(seconds=float("nan"))


class InputAndVoiceTests(unittest.TestCase):
    def test_focus_loss_prevents_typing(self):
        with patch.object(ActionExecutor, "_start_kill_switch_listener"), patch("src.executor.pyautogui.write") as write:
            executor = ActionExecutor(dry_run=False)
            executor.focus_guard = lambda: False
            result = executor.execute_single_action({"name": "type", "args": {"text": "secret"}}, (100, 100), False)
            self.assertEqual(result["status"], "error")
            write.assert_not_called()

    def test_cleanup_held_keys(self):
        with patch.object(ActionExecutor, "_start_kill_switch_listener"), patch("src.executor.pyautogui.keyUp") as up:
            executor = ActionExecutor(dry_run=False)
            executor._held_keys.add("shift")
            executor.stop()
            up.assert_called_once_with("shift", _pause=False)

    def test_unicode_without_clipboard_fails(self):
        with patch.object(ActionExecutor, "_start_kill_switch_listener"), patch("src.executor.pyperclip", None):
            with ActionExecutor() as executor, self.assertRaises(RuntimeError):
                executor._type_text_safely("اردو")

    def test_voice_opt_in_and_commands(self):
        recorder = Recorder()
        self.assertFalse(recorder.recording)
        with self.assertRaises(RuntimeError):
            recorder.stop()
        self.assertEqual(command("STOP"), "stop")
        self.assertEqual(command("Please stop changing the title"), "task")

    def test_audio_sdk_contract(self):
        client = MagicMock()
        client.audio.transcriptions.create.return_value = NS(text="بڑا عنوان")
        client.audio.speech.create.return_value = NS(content=b"wav")
        speech = Speech(client)
        self.assertEqual(speech.transcribe(io.BytesIO(b"wav"), "ur"), "بڑا عنوان")
        self.assertEqual(speech.synthesize("Hello"), b"wav")
        self.assertEqual(client.audio.transcriptions.create.call_args.kwargs["extra_body"]["languages"], ["ur"])


if __name__ == "__main__":
    unittest.main()
