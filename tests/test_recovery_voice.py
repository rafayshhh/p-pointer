"""Recovery, voice transport and routed workflow tests with injected dependencies."""
import asyncio
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch
import test_v2
from test_v2 import params
from src.actions import DesktopAction
from src.providers import Reply, Usage, ProviderError
from src.task_engine import Budget
from src.realtime_voice import _bounded, OpenAIRealtimeTranscriber
from src.workflow import Workflow


class RecoveryTests(unittest.TestCase):
    setup_engine = test_v2.EngineTests.setup_engine

    def test_interrupted_drag_releases_button_before_destination(self):
        from src.executor import ActionExecutor
        with patch("src.executor.ActionExecutor._start_kill_switch_listener"), patch("src.executor.pyautogui") as input_api:
            input_api.FailSafeException = type("Failsafe", (Exception,), {})
            executor = ActionExecutor(dry_run=False)
            checks = iter([True, True, False])
            executor.focus_guard = lambda: next(checks, False)
            with self.assertRaises(RuntimeError):
                executor._dispatch_physical_action("drag_and_drop", {}, 10, 10, (100, 100))
            input_api.mouseUp.assert_called()
            self.assertFalse(executor._held_buttons)
            self.assertLess(input_api.moveTo.call_count, 31)

    def test_saved_exhausted_budget_never_captures(self):
        state = dict(id="a" * 32, instruction="original", actions=2, allowed_windows=["photoshop"])
        engine, provider, executor, capture = self.setup_engine([Reply()], budget=Budget(actions=2), resume_state=state)
        self.assertEqual(engine.run("resume").status, "partially_completed")
        capture.assert_not_called()
        provider.start.assert_not_called()

    def test_uncertain_action_never_replayed(self):
        state = dict(id="b" * 32, instruction="original", actions=1, allowed_windows=["photoshop"],
                     pending={"intent": "possibly executed"}, records=[])
        engine, provider, executor, capture = self.setup_engine([Reply()], resume_state=state)
        engine.run("resume")
        self.assertIn("never replay blindly", provider.start.call_args.args[0])
        self.assertEqual(capture.call_count, 1)
        executor.execute_single_action.assert_not_called()

    def test_revision_cannot_bypass_token_budget(self):
        engine, provider, executor, _ = self.setup_engine([Reply()], budget=Budget(tokens=1))
        provider.usage = Usage(input_tokens=1)
        engine.revise("new work")
        self.assertEqual(engine.run("task").status, "partially_completed")
        provider.revise.assert_not_called()

    def test_password_focus_blocks_typing(self):
        action = DesktopAction(action="type", text="private", intent="type", expected_result="text", target_window="Photoshop")
        engine, _, executor, _ = self.setup_engine([Reply(calls=[("c", action)])], inspect_focus=lambda: NS(password=True))
        self.assertEqual(engine.run("task").status, "blocked")
        executor.execute_single_action.assert_not_called()

    def test_runtime_restores_uncertain_request_reservation(self):
        from src.config import Settings, ModelProfile
        from src.runtime import Runtime
        settings = Settings(profiles={"p": ModelProfile(provider="openai", model="test")}, selected="p",
                            authorized_providers={"openai"}, persist_history=True, max_usd=1)
        state = {"authorized_providers": ["openai"], "billing": {"spent_usd": ".4", "reserved_usd": ".5"}}
        with patch("src.runtime.CheckpointStore") as store, patch("src.runtime.Router"):
            store.return_value.load.return_value = state
            runtime = Runtime(settings, resume_id="a" * 32)
            with self.assertRaises(ProviderError): runtime.ledger.reserve(.2, "openai")


class WorkflowTests(unittest.TestCase):
    def test_plan_actions_and_context_rotation(self):
        router = MagicMock()
        router.settings.roles = {}
        router.settings.critique_rounds = 1
        planner, first, rotated = MagicMock(), MagicMock(), MagicMock()
        planner.report.return_value = {"objective": "write", "milestones": ["type"], "verification": ["read file"]}
        first.start.return_value = Reply(calls=[("c", DesktopAction(**params()))])
        first.turns = first.max_context_turns = 1
        rotated.start.return_value = Reply("Review output")
        router.session.side_effect = [planner, first, rotated]
        workflow = Workflow(router)
        workflow.observation_context("Photoshop")
        self.assertTrue(workflow.start("write", b"image").calls)
        self.assertFalse(workflow.submit([{"result": {"status": "executed", "screen_changed": True}}], b"fresh").calls)
        first.submit.assert_not_called()
        self.assertIn("Never replay", rotated.start.call_args.args[0])
        self.assertEqual(rotated.start.call_args.args[1], b"fresh")

    def test_cancel_during_planning_prevents_executor(self):
        router = MagicMock()
        workflow = Workflow(router)
        def report(*args):
            workflow.cancel()
            return {"objective": "write", "milestones": ["type"], "verification": ["read file"]}
        router.session.return_value.report.side_effect = report
        with self.assertRaises(ProviderError): workflow.start("task", b"image")
        self.assertEqual(router.session.call_count, 1)


class RealtimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_sender_failure_cancels_receiver_immediately(self):
        cleaned = asyncio.Event()
        async def sender(): raise ValueError("send failed")
        async def receiver():
            try: await asyncio.sleep(30)
            finally: cleaned.set()
        with self.assertRaises(ValueError): await _bounded(sender, receiver, asyncio.Event(), 1)
        self.assertTrue(cleaned.is_set())

    async def test_openai_audio_wire_and_completed_transcript(self):
        sent, received = [], []
        committed = asyncio.Event()
        class Connection:
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
            async def send(self, message):
                event = json.loads(message)
                sent.append(event)
                if event["type"] == "input_audio_buffer.commit": committed.set()
            def __aiter__(self): return self.events()
            async def events(self):
                await committed.wait()
                yield json.dumps({"type": "conversation.item.input_audio_transcription.delta", "delta": "hello"})
                yield json.dumps({"type": "conversation.item.input_audio_transcription.completed", "transcript": "hello world"})
        async def chunks(): yield b"\x01\x00" * 100
        with patch("src.realtime_voice.load_key", return_value="test"):
            await OpenAIRealtimeTranscriber(connector=lambda *a, **k: Connection()).run(chunks(), lambda *args: received.append(args), max_seconds=1)
        self.assertEqual(sent[0]["session"]["audio"]["input"]["format"]["rate"], 24000)
        self.assertEqual(sent[-1]["type"], "input_audio_buffer.commit")
        self.assertEqual(received[-1], ("hello world", True))


if __name__ == "__main__": unittest.main()
