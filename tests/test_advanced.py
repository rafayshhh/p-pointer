"""Offline contract, state-recovery and privacy regression coverage."""
import asyncio
import base64
import io
import json
import os
from pathlib import Path
from decimal import Decimal
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch
from PIL import Image
from pydantic import ValidationError
from src.actions import DesktopAction
from src.assets import AssetLibrary, ImageGenerator
from src.billing import SpendLedger
from src.config import Settings, ModelProfile, save_settings, load_settings
from src.geometry import Viewport
from src.native import translate
from src.persistence import CheckpointStore, WindowsProtector
from src.providers import Session, ProviderError, Reply, Usage
from src.routing import Router
from src.hybrid import PrecisionPlan
from src.verification import inspect_output, contrast_ratio, layout_issues
from src.voice import VoiceActivity, Speech
from src.accessibility import Control, grounded_click
from src.workflow import Workflow


def png(size=(100, 80)):
    out = io.BytesIO()
    Image.new("RGB", size).save(out, format="PNG")
    return out.getvalue()


class Block(NS):
    def model_dump(self, **kwargs): return vars(self)


class ConfigurationTests(unittest.TestCase):
    def test_config_round_trip_and_no_secret_field(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "settings.json"
            settings = Settings(profiles={"a": ModelProfile(provider="openai", model="chosen")}, selected="a", authorized_providers={"openai"})
            save_settings(settings, path)
            self.assertEqual(load_settings(path), settings)
            self.assertFalse(path.with_suffix(".json.tmp").exists())
        with self.assertRaises(ValidationError): Settings(api_key="secret")

    def test_invalid_profile_reference(self):
        with self.assertRaises(ValidationError): Settings(selected="missing")
        with self.assertRaises(ValidationError): Settings(max_usd=float("nan"))

    def test_single_provider_never_silently_falls_back(self):
        settings = Settings(profiles={"a": ModelProfile(provider="openai", model="a"),
                                      "b": ModelProfile(provider="claude", model="b")},
                            selected="a", authorized_providers={"claude"})
        router = Router(settings, available=lambda p: True)
        with self.assertRaises(ProviderError): router.select("executor")

    def test_auto_filters_capability_consent_and_availability(self):
        settings = Settings(routing="auto", profiles={
            "unauthorized": ModelProfile(provider="claude", model="a", priority=100),
            "text_only": ModelProfile(provider="openai", model="b", capabilities={"text"}),
            "vision": ModelProfile(provider="openai", model="c", input_per_million=1),
            "expensive": ModelProfile(provider="openai", model="d", input_per_million=10)}, authorized_providers={"openai"})
        router = Router(settings, available=lambda p: True)
        self.assertEqual(router.select("executor")[0], "vision")

    def test_custom_role_and_fallback_disclosure(self):
        events = []
        settings = Settings(routing="custom", allow_fallback=True, selected="a", roles={"planner": "b"},
            profiles={"a": ModelProfile(provider="openai", model="a"), "b": ModelProfile(provider="claude", model="b")},
            authorized_providers={"openai", "claude"})
        router = Router(settings, available=lambda p: True, event=events.append)
        first = router.session("executor")
        self.assertEqual(router.session("planner").name, "claude")
        self.assertEqual(router.fallback("executor", first).name, "claude")
        self.assertEqual(events[-1]["provider"], "claude")


class BillingTests(unittest.TestCase):
    def test_reservation_race_cannot_oversubscribe(self):
        from concurrent.futures import ThreadPoolExecutor
        ledger = SpendLedger(1)
        def reserve(_):
            try: return ledger.reserve(.25, "openai")
            except ProviderError: return None
        with ThreadPoolExecutor(8) as pool: tickets = list(pool.map(reserve, range(20)))
        self.assertEqual(len([x for x in tickets if x]), 4)
        self.assertEqual(ledger.snapshot()["reserved_usd"], "1.00")

    def test_unknown_billing_consumes_reservation(self):
        ledger = SpendLedger(.5)
        ledger.settle(ledger.reserve(.25, "openai"))
        ledger.settle(ledger.reserve(.25, "claude"), .1)
        self.assertEqual(ledger.spent, Decimal(".35"))
        with self.assertRaises(ProviderError): ledger.reserve(.25, "openai")

    def test_invalid_and_overestimate(self):
        with self.assertRaises(ValueError): SpendLedger(float("nan"))
        ledger = SpendLedger(1)
        ledger.settle(ledger.reserve(.25, "openai"), 1.1)
        with self.assertRaises(ProviderError): ledger.reserve(.01, "openai")

    def test_provider_accounts_tokens_once_and_charges_errors(self):
        ledger = SpendLedger(1)
        client = MagicMock()
        client.responses.create.return_value = NS(id="r1", output=[], output_text="", usage=NS(input_tokens=100, output_tokens=50))
        session = Session("openai", "configured", client=client, ledger=ledger, rates=(1, 2))
        session.start("task", png())
        self.assertEqual(session.usage.input_tokens, 100)
        self.assertEqual(ledger.spent, Decimal(".0002"))
        client.responses.create.side_effect = RuntimeError("secret")
        with self.assertRaises(ProviderError): session.submit([], png())
        self.assertEqual(ledger.spent, Decimal(".2502"))


class NativeTests(unittest.TestCase):
    def test_openai_pixel_mapping(self):
        action = translate("openai", "click", {"x": 50, "y": 20, "button": "right"}, (100, 80), "Photoshop")
        self.assertEqual((action.x, action.y, action.action), (500, 250, "right_click"))

    def test_claude_modifiers_and_drag(self):
        action = translate("claude", "left_click_drag", {"coordinate": [80, 40], "start_coordinate": [20, 10], "text": "shift"}, (100, 80), "Photoshop")
        self.assertEqual((action.x, action.end_x), (200, 800))
        self.assertEqual(action.modifiers, ["shift"])

    def test_claude_cursor_and_zoom(self):
        self.assertEqual(translate("claude", "left_click", {}, (100, 80), "Photoshop", (25, 20)).x, 250)
        zoom = translate("claude", "zoom", {"region": [10, 10, 90, 70]}, (100, 80), "Photoshop")
        self.assertEqual(zoom.action, "capture_region")

    def test_bad_native_inputs_rejected(self):
        for p in [{"x": float("nan"), "y": 1}, {"x": -1, "y": 1}, {"x": 100, "y": 1}]:
            with self.assertRaises(ProviderError): translate("openai", "click", p, (100, 80), "Photoshop")
        with self.assertRaises(ProviderError): translate("claude", "left_click", {}, (100, 80), "Photoshop")
        with self.assertRaises(ProviderError): translate("gemini", "click", {"safety_decision": {"decision": "block"}}, (100, 80), "Photoshop")

    def test_openai_native_roundtrip_safety_ack(self):
        client = MagicMock()
        client.responses.create.side_effect = [NS(id="r1", output_text="Review", usage=None, output=[NS(type="computer_call", call_id="c1",
            actions=[Block(type="click", x=50, y=20, button="left")], pending_safety_checks=[Block(id="safety1", code="sensitive", message="Review")])]),
            NS(id="r2", output_text="Done", output=[], usage=None)]
        session = Session("openai", "configured-native", client=client, mode="native")
        session.observation_context("Photoshop")
        self.assertEqual(session.start("task", png()).calls[0][1].x, 500)
        with self.assertRaises(ProviderError): session.submit([{"id": "c1", "result": {"status": "executed"}}], png())
        session.submit([{"id": "c1", "result": {"status": "executed", "safety_acknowledgement": True}}], png())
        request = client.responses.create.call_args.kwargs
        self.assertEqual(request["tools"], [{"type": "computer"}])
        self.assertEqual(request["input"][0]["acknowledged_safety_checks"][0]["id"], "safety1")

    def test_native_batch_is_never_executed_blindly(self):
        client = MagicMock()
        client.responses.create.return_value = NS(id="r1", output_text="", usage=None, output=[NS(type="computer_call", call_id="c1",
            actions=[Block(type="click", x=1, y=1), Block(type="type", text="unsafe")])])
        session = Session("openai", "native", client=client, mode="native")
        session.observation_context("Photoshop")
        with self.assertRaises(ProviderError): session.start("task", png())

    def test_claude_toolset_and_discriminator(self):
        client = MagicMock()
        client.messages.create.return_value = NS(id="c1", usage=None,
            content=[Block(type="tool_use", id="tool1", toolset_name="computer", name="left_click", input={"coordinate": [50, 40]})])
        session = Session("claude", "native", client=client, mode="native")
        session.observation_context("Photoshop")
        self.assertEqual(session.start("task", png()).calls[0][1].y, 500)
        self.assertTrue(client.messages.create.call_args.kwargs["tool_choice"]["disable_parallel_tool_use"])

    def test_gemini_native_preserves_tool_result_name(self):
        client = MagicMock()
        client.interactions.create.return_value = NS(id="g1", usage=None, output_text="", steps=[NS(type="function_call", id="c1", name="click", arguments={"x": 500, "y": 250})])
        session = Session("gemini", "native", client=client, mode="native")
        session.observation_context("Photoshop")
        session.start("task", png())
        session.submit([{"id": "c1", "result": {"status": "executed"}}], png())
        self.assertEqual(client.interactions.create.call_args.kwargs["input"][0]["name"], "click")


class StreamingTests(unittest.TestCase):
    def test_openai_only_public_text_and_complete_actions(self):
        client = MagicMock()
        events = []
        final = NS(id="r1", output_text="visible", output=[], usage=NS(input_tokens=2, output_tokens=3))
        client.responses.create.return_value = iter([NS(type="response.reasoning_text.delta", delta="private"),
            NS(type="response.output_text.delta", delta="visible"), NS(type="response.completed", response=final)])
        session = Session("openai", "model", client=client, stream=True, event=events.append)
        self.assertEqual(session.start("task", png()).text, "visible")
        self.assertEqual(events, [{"type": "text_delta", "text": "visible"}])

    def test_incomplete_stream_never_yields_partial_action(self):
        client = MagicMock()
        client.responses.create.return_value = iter([NS(type="response.output_text.delta", delta="partial")])
        with self.assertRaises(ProviderError): Session("openai", "model", client=client, stream=True).start("task", png())

    def test_claude_final_message_and_gemini_final_snapshot(self):
        client = MagicMock()
        stream = client.messages.stream.return_value.__enter__.return_value
        stream.text_stream = iter(["hello"])
        stream.get_final_message.return_value = NS(id="c1", usage=None, content=[Block(type="text", text="hello")])
        self.assertEqual(Session("claude", "model", client=client, stream=True).start("task", png()).text, "hello")
        client.interactions.create.return_value = iter([NS(event_type="interaction.completed", interaction=NS(id="g1", steps=[], output_text="done", usage=None))])
        self.assertEqual(Session("gemini", "model", client=client, stream=True).start("task", png()).text, "done")


class GeometryAndEvidenceTests(unittest.TestCase):
    def test_negative_origin_and_dpi_mapping(self):
        viewport = Viewport(-1920, -200, 3840, 2160)
        self.assertEqual(viewport.to_desktop(500, 500), (0, 880))
        self.assertEqual(viewport.to_desktop(1000, 1000), (1919, 1959))
        self.assertEqual(Viewport(0, 0, 3000, 2000).crop_box([100, 100, 900, 900]), (300, 200, 2700, 1800))
        with self.assertRaises(ValueError): viewport.to_desktop(float("nan"), 2)

    def test_accessibility_target_protected_and_onscreen(self):
        viewport = Viewport(-100, 0, 500, 500)
        control = Control("Canvas", 50000, 1, False, (-50, 20, 50, 100))
        self.assertEqual(grounded_click(control, viewport, "Photoshop").x, 200)
        with self.assertRaises(ValueError): grounded_click(Control("password", 50004, 1, True, control.bounds), viewport, "Photoshop")

    def test_output_evidence_rejects_wrong_size_old_file_and_text(self):
        with tempfile.TemporaryDirectory() as d:
            image = Path(d) / "output.png"
            image.write_bytes(png())
            self.assertEqual(inspect_output(image, expected_size=(100, 80))["width"], 100)
            with self.assertRaises(ValueError): inspect_output(image, expected_size=(1080, 1350))
            with self.assertRaises(ValueError): inspect_output(image, modified_after=image.stat().st_mtime + 10)
            text = Path(d) / "unicode.txt"
            text.write_text("Hello\nاردو", encoding="utf-8")
            self.assertTrue(inspect_output(text, expected_text="Hello\nاردو")["text_matches"])
            with self.assertRaises(ValueError): inspect_output(text, expected_text="wrong")

    def test_measurable_design_checks(self):
        self.assertAlmostEqual(contrast_ratio((0, 0, 0), (255, 255, 255)), 21)
        self.assertTrue(layout_issues((100, 100), {"title": (-1, 0, 110, 20)}))


class AssetAndHybridTests(unittest.TestCase):
    def test_asset_rights_and_provenance(self):
        with tempfile.TemporaryDirectory() as d:
            library = AssetLibrary(d)
            with self.assertRaises(ValueError): library.add(png(), "user", "")
            asset = library.add(png(), "user", "owned")
            self.assertEqual(library.list()[0].sha256, asset.sha256)
            self.assertIn("smart object", library.placement_instruction(asset))
            self.assertEqual(len(list(Path(d).glob("*.png"))), 1)

    def test_image_provider_contracts(self):
        with tempfile.TemporaryDirectory() as d:
            client = MagicMock()
            client.images.generate.return_value = NS(data=[NS(b64_json=base64.b64encode(png()).decode())])
            asset = ImageGenerator("openai", "configured-image", client, AssetLibrary(d)).generate("Background texture")
            self.assertEqual(asset.provider, "openai")
            client.models.generate_content.return_value = NS(parts=[NS(inline_data=NS(data=png()))])
            asset = ImageGenerator("gemini", "configured-image", client, AssetLibrary(d)).generate("Background texture")
            self.assertEqual(asset.provider, "gemini")

    def test_hybrid_requires_target_rejects_code_and_overwrite(self):
        with self.assertRaises(ValidationError): PrecisionPlan(operations=[{"operation": "eval", "contents": "malicious"}])
        with self.assertRaises(ValidationError): PrecisionPlan(operations=[{"operation": "create_text"}])
        plan = PrecisionPlan(operations=[{"operation": "create_document", "width": 1080, "height": 1350}])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "plan.json"
            plan.export(path)
            with self.assertRaises(FileExistsError): plan.export(path)


class PersistenceAndVoiceTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_dpapi_round_trip_without_plaintext(self):
        with tempfile.TemporaryDirectory() as d:
            store = CheckpointStore(d)
            state = {"instruction": "private task text", "status": "paused", "actions": 3}
            task_id = store.save(state)
            self.assertNotIn(b"private task text", next(Path(d).glob("*.json")).read_bytes())
            self.assertEqual(store.load(task_id)["actions"], 3)
            self.assertEqual(len(store.history()), 1)
            with self.assertRaises(ValueError): store.load("../outside")

    def test_vad_requires_speech_then_silence(self):
        from array import array
        vad = VoiceActivity(rate=1000, silence_seconds=.5, speech_seconds=.2)
        silent = array("h", [0] * 500).tobytes()
        loud = array("h", [10000] * 250).tobytes()
        self.assertFalse(vad.feed(silent))
        self.assertFalse(vad.feed(loud))
        self.assertTrue(vad.feed(silent))

    def test_transcription_stream_requires_final(self):
        client = MagicMock()
        client.audio.transcriptions.create.return_value = iter([NS(type="transcript.text.delta", delta="Hello"), NS(type="transcript.text.done", text="Hello")])
        parts = []
        self.assertEqual(Speech(client).transcribe(io.BytesIO(b"wav"), on_delta=parts.append), "Hello")
        self.assertEqual(parts, ["Hello"])
        client.audio.transcriptions.create.return_value = iter([])
        with self.assertRaises(RuntimeError): Speech(client).transcribe(io.BytesIO(b"wav"), on_delta=parts.append)


if __name__ == "__main__": unittest.main()
