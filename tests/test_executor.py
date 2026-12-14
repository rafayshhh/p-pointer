"""Unit tests for src/executor.py."""

import unittest
from unittest.mock import patch
import pyautogui
from src.executor import (
    extract_coordinates,
    extract_destination_coordinates,
    has_coordinates,
    normalize_key,
    parse_hotkey_keys,
    compute_scroll_parameters,
    ActionExecutor,
)


class TestCoordinateAndKeyHelpers(unittest.TestCase):
    """Tests for coordinate extraction, drag targets, scrolling, and key mapping."""

    def test_direct_xy(self):
        x, y = extract_coordinates({"x": 250, "y": 750})
        self.assertEqual((x, y), (250.0, 750.0))

    def test_integer_near_zero_not_rescaled_as_unit_float(self):
        # Integer (1, 1) on 0-999 grid must stay (1.0, 1.0), not scale to (1000.0, 1000.0)
        x, y = extract_coordinates({"x": 1, "y": 1})
        self.assertEqual((x, y), (1.0, 1.0))

    def test_normalized_unit_floats(self):
        x, y = extract_coordinates({"x": 0.5, "y": 0.25})
        self.assertEqual((x, y), (500.0, 250.0))

    def test_start_xy_for_drag(self):
        args = {"start_x": 120, "start_y": 240, "end_x": 600, "end_y": 700}
        self.assertTrue(has_coordinates(args))
        self.assertEqual(extract_coordinates(args), (120.0, 240.0))
        self.assertEqual(extract_destination_coordinates(args), (600.0, 700.0))

    def test_destination_xy_aliases(self):
        self.assertEqual(
            extract_destination_coordinates({"destination_x": 400, "destination_y": 800}),
            (400.0, 800.0),
        )
        self.assertEqual(
            extract_destination_coordinates({"to_x": 300, "to_y": 400}),
            (300.0, 400.0),
        )

    def test_bounding_box_center_calculation(self):
        x, y = extract_coordinates({"box_2d": [100, 200, 500, 400]})
        self.assertEqual((x, y), (300.0, 300.0))

    def test_bounding_box_normalized_floats(self):
        x, y = extract_coordinates({"bbox": [0.1, 0.2, 0.5, 0.4]})
        self.assertEqual((x, y), (300.0, 300.0))

    def test_normalize_key_gemini_x11_aliases(self):
        pairs = {
            "Return": "enter",
            "Control": "ctrl",
            "Control_L": "ctrl",
            "Escape": "esc",
            "BackSpace": "backspace",
            "Super_L": "win",
            "Meta": "win",
            "Page_Up": "pageup",
            "Page_Down": "pagedown",
            "ArrowUp": "up",
            "ArrowDown": "down",
            "ArrowLeft": "left",
            "ArrowRight": "right",
            "Caps_Lock": "capslock",
            "S": "s",
        }
        for raw, expected in pairs.items():
            mapped = normalize_key(raw)
            self.assertEqual(mapped, expected)
            self.assertTrue(pyautogui.isValidKey(mapped), f"Invalid PyAutoGUI key: {mapped}")

    def test_parse_hotkey_keys(self):
        self.assertEqual(parse_hotkey_keys("Control+Shift+S"), ["ctrl", "shift", "s"])
        self.assertEqual(parse_hotkey_keys(["Control", "Return"]), ["ctrl", "enter"])

    def test_compute_scroll_parameters(self):
        self.assertEqual(
            compute_scroll_parameters({"direction": "up", "magnitude_in_pixels": 300}),
            ("vertical", 3),
        )
        self.assertEqual(
            compute_scroll_parameters({"direction": "down", "magnitude_in_pixels": 300}),
            ("vertical", -3),
        )
        self.assertEqual(
            compute_scroll_parameters({"direction": "left", "magnitude_in_pixels": 200}),
            ("horizontal", -2),
        )
        self.assertEqual(
            compute_scroll_parameters({"direction": "right", "magnitude_in_pixels": 200}),
            ("horizontal", 2),
        )


class TestActionExecutor(unittest.TestCase):
    """Tests for ActionExecutor safety, denormalization, and physical dispatch."""

    def setUp(self):
        self.screen_size = (1920, 1080)

    def test_denormalize_corner_failsafe_avoidance(self):
        with ActionExecutor(dry_run=True) as executor:
            px, py = executor.denormalize_coordinates(0, 0, 1920, 1080)
            self.assertEqual((px, py), (1, 1))
            self.assertNotIn((px, py), pyautogui.FAILSAFE_POINTS)

            px_max, py_max = executor.denormalize_coordinates(1000, 1000, 1920, 1080)
            self.assertEqual((px_max, py_max), (1918, 1078))
            self.assertNotIn((px_max, py_max), pyautogui.FAILSAFE_POINTS)

    def test_dry_run_all_desktop_actions(self):
        with ActionExecutor(dry_run=True, max_steps=20) as executor:
            cases = [
                ({"name": "click_at", "args": {"x": 500, "y": 500}}, "left-click"),
                ({"name": "right_click", "args": {"x": 500, "y": 500}}, "right-click"),
                ({"name": "double_click", "args": {"x": 500, "y": 500}}, "double-click"),
                ({"name": "triple_click", "args": {"x": 500, "y": 500}}, "triple-click"),
                ({"name": "middle_click", "args": {"x": 500, "y": 500}}, "middle-click"),
                ({"name": "mouse_down", "args": {"x": 500, "y": 500}}, "press and hold"),
                ({"name": "mouse_up", "args": {"x": 500, "y": 500}}, "release mouse"),
                ({"name": "hover_at", "args": {"x": 500, "y": 500}}, "move mouse cursor"),
                ({"name": "type_text_at", "args": {"x": 100, "y": 200, "text": "Hi", "press_enter": True}}, "press enter"),
                ({"name": "press_key", "args": {"key": "Return"}}, "'enter'"),
                ({"name": "key_down", "args": {"key": "Control"}}, "hold down key: 'ctrl'"),
                ({"name": "key_up", "args": {"key": "Control"}}, "release key: 'ctrl'"),
                ({"name": "keyboard_shortcut", "args": {"keys": ["Control", "s"]}}, "['ctrl', 's']"),
                ({"name": "scroll_document", "args": {"direction": "up", "magnitude_in_pixels": 300}}, "vertical"),
                ({"name": "drag_and_drop", "args": {"start_x": 100, "start_y": 100, "end_x": 500, "end_y": 500}}, "(960, 540)"),
                ({"name": "take_screenshot", "args": {}}, "fresh screenshot"),
                ({"name": "wait", "args": {"seconds": 1}}, "wait"),
            ]
            for action, substr in cases:
                res = executor.execute_single_action(action, self.screen_size)
                self.assertEqual(res["status"], "dry_run_success")
                self.assertIn(substr, res["details"].lower())

    def test_unsupported_action_does_not_click(self):
        with ActionExecutor(dry_run=False, max_steps=5) as executor:
            with patch("src.executor.pyautogui.click") as mock_click:
                res = executor.execute_single_action(
                    {"name": "delete_hard_drive", "args": {}},
                    self.screen_size,
                    prompt_confirm=False,
                )
                self.assertEqual(res["status"], "unsupported_action")
                mock_click.assert_not_called()

    def test_live_dispatch_drag_scroll_keys_and_type(self):
        with ActionExecutor(dry_run=False, max_steps=10) as executor:
            with (
                patch("src.executor.pyautogui.moveTo") as mock_move,
                patch("src.executor.pyautogui.dragTo") as mock_drag,
                patch("src.executor.pyautogui.mouseDown"),
                patch("src.executor.pyautogui.mouseUp"),
                patch("src.executor.pyautogui.scroll") as mock_scroll,
                patch("src.executor.pyautogui.hscroll") as mock_hscroll,
                patch("src.executor.pyautogui.press") as mock_press,
                patch("src.executor.pyautogui.hotkey") as mock_hotkey,
                patch("src.executor.pyautogui.click") as mock_click,
                patch("src.executor.pyautogui.write") as mock_write,
            ):
                # 1. drag_and_drop without double-denormalization
                res_drag = executor.execute_single_action(
                    {"name": "drag_and_drop", "args": {"start_x": 100, "start_y": 200, "end_x": 500, "end_y": 500}},
                    self.screen_size,
                    prompt_confirm=False,
                )
                self.assertEqual(res_drag["status"], "executed")
                mock_move.assert_any_call(192, 216, duration=0.4)
                mock_move.assert_called_with(960, 540, _pause=False)
                mock_drag.assert_not_called()

                # 2. scroll up & left
                executor.execute_single_action(
                    {"name": "scroll", "args": {"x": 500, "y": 500, "direction": "up", "magnitude_in_pixels": 300}},
                    self.screen_size,
                    prompt_confirm=False,
                )
                mock_scroll.assert_called_with(3)

                executor.execute_single_action(
                    {"name": "scroll", "args": {"x": 500, "y": 500, "direction": "left", "magnitude_in_pixels": 200}},
                    self.screen_size,
                    prompt_confirm=False,
                )
                mock_hscroll.assert_called_with(-2)

                # 3. press_key and keyboard_shortcut normalization
                executor.execute_single_action(
                    {"name": "press_key", "args": {"key": "Return"}},
                    self.screen_size,
                    prompt_confirm=False,
                )
                mock_press.assert_called_with("enter")

                executor.execute_single_action(
                    {"name": "keyboard_shortcut", "args": {"keys": ["Control", "S"]}},
                    self.screen_size,
                    prompt_confirm=False,
                )
                mock_hotkey.assert_called_with("ctrl", "s")

                # 4. type with clear_before_typing and press_enter
                executor.execute_single_action(
                    {"name": "type", "args": {"x": 500, "y": 500, "text": "Layer 1", "clear_before_typing": True, "press_enter": True}},
                    self.screen_size,
                    prompt_confirm=False,
                )
                mock_click.assert_called_with(960, 540)
                mock_hotkey.assert_called_with("ctrl", "a")
                self.assertEqual("".join(c.args[0] for c in mock_write.call_args_list), "Layer 1")
                mock_press.assert_called_with("enter")

    def test_safety_decision_forces_confirmation_even_when_auto_approve(self):
        with ActionExecutor(dry_run=False, max_steps=5) as executor:
            action = {
                "name": "click",
                "args": {
                    "x": 500,
                    "y": 500,
                    "safety_decision": {
                        "decision": "require_confirmation",
                        "explanation": "Sensitive action confirmation",
                    },
                },
            }
            with (
                patch("builtins.input", return_value="n"),
                patch("src.executor.pyautogui.click") as mock_click,
            ):
                res = executor.execute_single_action(action, self.screen_size, prompt_confirm=False)
                self.assertEqual(res["status"], "user_cancelled")
                mock_click.assert_not_called()

            with (
                patch("builtins.input", return_value="y"),
                patch("src.executor.pyautogui.moveTo"),
                patch("src.executor.pyautogui.click"),
            ):
                res = executor.execute_single_action(action, self.screen_size, prompt_confirm=False)
                self.assertEqual(res["status"], "executed")
                self.assertTrue(res.get("safety_acknowledgement"))

    def test_step_limit_and_kill_switch(self):
        with ActionExecutor(dry_run=True, max_steps=1) as executor:
            res1 = executor.execute_single_action({"name": "click", "args": {"x": 10, "y": 10}}, self.screen_size)
            self.assertEqual(res1["status"], "dry_run_success")
            res2 = executor.execute_single_action({"name": "click", "args": {"x": 20, "y": 20}}, self.screen_size)
            self.assertEqual(res2["status"], "step_limit_reached")

        with ActionExecutor(dry_run=True, max_steps=5) as executor:
            executor.aborted = True
            res = executor.execute_single_action({"name": "click", "args": {"x": 10, "y": 10}}, self.screen_size)
            self.assertEqual(res["status"], "aborted")


if __name__ == "__main__":
    unittest.main()
