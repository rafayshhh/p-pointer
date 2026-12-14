"""Action execution engine and safety guardrails for P-Pointer."""

import time
import math
from .geometry import enable_dpi_awareness
enable_dpi_awareness()
import pyautogui
from pynput import keyboard

try:
    import pyperclip
except ImportError:
    pyperclip = None

# Enable PyAutoGUI fail-safe: Moving the mouse to any corner raises FailSafeException
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.2

# Map Gemini / X11 / Web key names to PyAutoGUI KEY_NAMES
KEY_ALIASES: dict[str, str] = {
    "return": "enter",
    "kp_enter": "enter",
    "enter": "enter",
    "control": "ctrl",
    "control_l": "ctrl",
    "control_r": "ctrl",
    "ctrl": "ctrl",
    "ctrl_l": "ctrl",
    "ctrl_r": "ctrl",
    "alt": "alt",
    "alt_l": "alt",
    "alt_r": "alt",
    "option": "alt",
    "shift": "shift",
    "shift_l": "shift",
    "shift_r": "shift",
    "super": "win",
    "super_l": "win",
    "super_r": "win",
    "meta": "win",
    "meta_l": "win",
    "meta_r": "win",
    "command": "win",
    "cmd": "win",
    "windows": "win",
    "win_l": "win",
    "win_r": "win",
    "escape": "esc",
    "esc": "esc",
    "backspace": "backspace",
    "back_space": "backspace",
    "tab": "tab",
    "iso_left_tab": "tab",
    "space": "space",
    " ": "space",
    "delete": "delete",
    "del": "delete",
    "insert": "insert",
    "ins": "insert",
    "home": "home",
    "end": "end",
    "page_up": "pageup",
    "pageup": "pageup",
    "prior": "pageup",
    "page_down": "pagedown",
    "pagedown": "pagedown",
    "next": "pagedown",
    "arrowup": "up",
    "arrow_up": "up",
    "up": "up",
    "arrowdown": "down",
    "arrow_down": "down",
    "down": "down",
    "arrowleft": "left",
    "arrow_left": "left",
    "left": "left",
    "arrowright": "right",
    "arrow_right": "right",
    "right": "right",
    "caps_lock": "capslock",
    "capslock": "capslock",
    "num_lock": "numlock",
    "numlock": "numlock",
    "scroll_lock": "scrolllock",
    "scrolllock": "scrolllock",
    "print": "printscreen",
    "print_screen": "printscreen",
    "printscreen": "printscreen",
    "prtsc": "printscreen",
}

COORDINATE_KEYS = (
    "x",
    "y",
    "start_x",
    "start_y",
    "point",
    "box_2d",
    "box",
    "bbox",
    "bounding_box",
    "coordinate",
    "coordinates",
    "start_coordinate",
    "location",
    "target",
)

ACTION_ALIASES: dict[str, str] = {
    "click": "click",
    "left_click": "click",
    "click_at": "click",
    "right_click": "right_click",
    "context_click": "right_click",
    "double_click": "double_click",
    "triple_click": "triple_click",
    "middle_click": "middle_click",
    "mouse_down": "mouse_down",
    "long_press": "mouse_down",
    "mouse_up": "mouse_up",
    "hover": "move",
    "hover_at": "move",
    "move": "move",
    "move_cursor": "move",
    "cursor_position": "move",
    "drag": "drag_and_drop",
    "drag_to": "drag_and_drop",
    "drag_and_drop": "drag_and_drop",
    "type": "type",
    "type_text_at": "type",
    "write": "type",
    "text": "type",
    "input_text": "type",
    "press": "press_key",
    "press_key": "press_key",
    "key_press": "press_key",
    "key_down": "key_down",
    "key_up": "key_up",
    "hotkey": "hotkey",
    "shortcut": "hotkey",
    "keyboard_shortcut": "hotkey",
    "key_combination": "hotkey",
    "scroll": "scroll",
    "scroll_at": "scroll",
    "scroll_document": "scroll",
    "wait": "wait",
    "sleep": "wait",
    "take_screenshot": "take_screenshot",
    "screenshot": "take_screenshot",
    "draw_path": "draw_path",
    "hold_key": "hold_key",
    "capture_region": "capture_region",
}

COORD_ACTIONS = frozenset({
    "click",
    "right_click",
    "double_click",
    "triple_click",
    "middle_click",
    "mouse_down",
    "mouse_up",
    "move",
    "drag_and_drop",
})


def normalize_key(key: str) -> str:
    """Translate Gemini/X11/Web key tokens into valid PyAutoGUI key names."""
    raw = str(key).strip()
    if not raw:
        return raw
    lowered = raw.lower().replace("-", "_")
    if lowered in KEY_ALIASES:
        return KEY_ALIASES[lowered]
    if len(raw) == 1:
        return raw.lower() if raw.isalpha() else raw
    if pyautogui.isValidKey(lowered):
        return lowered
    return raw.lower()


def parse_hotkey_keys(keys) -> list[str]:
    """Parse and normalize a hotkey string (e.g. 'Control+S') or list."""
    if isinstance(keys, str):
        raw_list = [k.strip() for k in keys.split("+") if k.strip()]
    elif isinstance(keys, (list, tuple)):
        raw_list = [str(k).strip() for k in keys if str(k).strip()]
    else:
        raw_list = []
    return [normalize_key(k) for k in raw_list]


def _scale_coord_pair(raw_x, raw_y) -> tuple[float, float] | None:
    """Convert raw coordinate pair into 0-999 normalized floats, handling 0.0-1.0 unit floats."""
    try:
        x, y = float(raw_x), float(raw_y)
    except (ValueError, TypeError):
        return None

    # Only treat as 0.0-1.0 unit floats when at least one raw input is actually a float,
    # so integer grid points like (0, 1) or (1, 1) stay near top-left instead of (1000, 1000).
    has_float_input = isinstance(raw_x, float) or isinstance(raw_y, float)
    if has_float_input and 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
        x, y = x * 1000.0, y * 1000.0

    return round(x, 2), round(y, 2)


def has_coordinates(args: dict) -> bool:
    """Return True if action arguments contain any recognized coordinate field."""
    if not isinstance(args, dict):
        return False
    return any(k in args for k in COORDINATE_KEYS)


def extract_coordinates(args: dict) -> tuple[float, float]:
    """Robustly extract normalized coordinates (0-999) from model arguments.

    Handles varied API action formats:
    - Direct 'x'/'y' or 'start_x'/'start_y' keys
    - Point dict: {'point': {'x': 100, 'y': 200}}
    - Bounding boxes: {'box_2d': [ymin, xmin, ymax, xmax]} -> computes box center
    - Coordinate list/tuple: {'coordinate': [x, y]} or 4-item box
    - Normalized 0.0-1.0 floats: scaled automatically to 0-1000
    - Missing/malformed targets raise ValueError; never guess the screen center.
    """
    if not isinstance(args, dict):
        raise ValueError("Coordinate arguments must be an object")

    # 1. Direct coordinate key pairs
    for x_key, y_key in (("x", "y"), ("start_x", "start_y")):
        if x_key in args and y_key in args:
            scaled = _scale_coord_pair(args[x_key], args[y_key])
            if scaled is not None:
                return scaled

    # 2. Point dict: {'point': {'x': ..., 'y': ...}}
    point_val = args.get("point")
    if isinstance(point_val, dict) and "x" in point_val and "y" in point_val:
        scaled = _scale_coord_pair(point_val["x"], point_val["y"])
        if scaled is not None:
            return scaled

    # 3. Bounding box formats: [ymin, xmin, ymax, xmax]
    for bbox_key in ("box_2d", "box", "bbox", "bounding_box"):
        bbox = args.get(bbox_key)
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            try:
                ymin, xmin, ymax, xmax = [float(v) for v in bbox]
                is_float = any(isinstance(v, float) for v in bbox)
                cx = (xmin + xmax) / 2.0
                cy = (ymin + ymax) / 2.0
                if is_float and 0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0:
                    cx, cy = cx * 1000.0, cy * 1000.0
                return round(cx, 2), round(cy, 2)
            except (ValueError, TypeError):
                pass

    # 4. Coordinate list/tuple
    for key in ("coordinate", "coordinates", "start_coordinate", "point", "location", "target"):
        val = args.get(key)
        if isinstance(val, (list, tuple)):
            if len(val) == 2:
                scaled = _scale_coord_pair(val[0], val[1])
                if scaled is not None:
                    return scaled
            elif len(val) == 4:
                try:
                    ymin, xmin, ymax, xmax = [float(v) for v in val]
                    is_float = any(isinstance(v, float) for v in val)
                    cx = (xmin + xmax) / 2.0
                    cy = (ymin + ymax) / 2.0
                    if is_float and 0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0:
                        cx, cy = cx * 1000.0, cy * 1000.0
                    return round(cx, 2), round(cy, 2)
                except (ValueError, TypeError):
                    pass

    raise ValueError("No valid explicit coordinates")


def extract_destination_coordinates(args: dict) -> tuple[float, float] | None:
    """Extract normalized destination coordinates (0-999) for drag actions."""
    if not isinstance(args, dict):
        return None

    for x_key, y_key in (("end_x", "end_y"), ("destination_x", "destination_y"), ("to_x", "to_y")):
        if x_key in args and y_key in args:
            scaled = _scale_coord_pair(args[x_key], args[y_key])
            if scaled is not None:
                return scaled

    for key in ("end_coordinate", "end_point", "destination", "to"):
        val = args.get(key)
        if isinstance(val, dict) and "x" in val and "y" in val:
            scaled = _scale_coord_pair(val["x"], val["y"])
            if scaled is not None:
                return scaled
        if isinstance(val, (list, tuple)) and len(val) == 2:
            scaled = _scale_coord_pair(val[0], val[1])
            if scaled is not None:
                return scaled

    return None


def compute_scroll_parameters(args: dict) -> tuple[str, int]:
    """Resolve normalized scroll direction and PyAutoGUI wheel click count.

    Returns:
        tuple (axis, clicks) where axis is 'vertical' or 'horizontal', and clicks
        is signed (+up / -down for vertical, +right / -left for horizontal).
    """
    direction = str(args.get("direction", "")).strip().lower()
    raw_mag = args.get(
        "magnitude_in_pixels",
        args.get("magnitude", args.get("amount", args.get("clicks"))),
    )

    if direction in ("up", "down", "left", "right"):
        pixels = abs(int(raw_mag)) if raw_mag is not None else 300
        # PyAutoGUI scroll() expects wheel ticks/clicks (~100px per notch on Windows)
        ticks = max(1, round(pixels / 100)) if pixels > 20 else max(1, pixels)
        if direction == "up":
            return "vertical", ticks
        if direction == "down":
            return "vertical", -ticks
        if direction == "right":
            return "horizontal", ticks
        return "horizontal", -ticks

    if "delta_x" in args and args.get("delta_x", 0) != 0:
        return "horizontal", int(args["delta_x"])

    clicks = int(args.get("amount", args.get("clicks", args.get("delta_y", -3))))
    return "vertical", clicks


class ActionExecutor:
    """Manages safe action execution with kill-switches and dry-run guardrails."""

    def __init__(self, dry_run: bool = True, max_steps: int | None = 1):
        self.dry_run = dry_run
        self.max_steps = max_steps
        self.step_count = 0
        self.aborted = False
        self._listener = None
        self._held_keys = set()
        self._held_buttons = set()
        self.focus_guard = None
        self.viewport = None
        self._start_kill_switch_listener()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()

    def __del__(self):
        self.stop()

    def _start_kill_switch_listener(self):
        """Start a background keyboard listener for the Esc key."""
        def on_press(key):
            if key == keyboard.Key.esc:
                print("\n" + "!" * 60)
                print("[EMERGENCY KILL SWITCH TRIGGERED]: Esc pressed! Halting immediately.")
                print("!" * 60)
                self.aborted = True
                self.release_inputs()
                return False  # Stop listener

        try:
            self._listener = keyboard.Listener(on_press=on_press)
            self._listener.daemon = True
            self._listener.start()
        except Exception as e:
            print(f"[WARN]: Could not start keyboard hook for Esc kill-switch: {e}")

    def stop(self):
        """Stop background listeners cleanly."""
        self.release_inputs()
        if self._listener is not None and self._listener.is_alive():
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def release_inputs(self):
        """Release only inputs held by this executor, even with cursor failsafe engaged."""
        for key in list(getattr(self, "_held_keys", ())):
            try:
                pyautogui.keyUp(key, _pause=False)
            except pyautogui.FailSafeException:
                pyautogui.platformModule._keyUp(key)
            finally:
                self._held_keys.discard(key)
        for button in list(getattr(self, "_held_buttons", ())):
            try:
                pyautogui.mouseUp(button=button, _pause=False)
            except pyautogui.FailSafeException:
                x, y = pyautogui.position()
                pyautogui.platformModule._mouseUp(x, y, button)
            finally:
                self._held_buttons.discard(button)

    def _check_input(self):
        if self.aborted:
            raise RuntimeError("Input cancelled")
        if self.focus_guard and not self.focus_guard():
            raise RuntimeError("Foreground window changed")

    def denormalize_coordinates(
        self, norm_x: float, norm_y: float, screen_w: int, screen_h: int
    ) -> tuple[int, int]:
        """Convert Gemini's 0-999 normalized grid into actual screen pixels.

        Protects against false-positive failsafe triggers by slightly offsetting
        coordinates if they land directly on PyAutoGUI's corner failsafe points.
        """
        if self.viewport is not None:
            return self.viewport.to_desktop(norm_x, norm_y)
        pixel_x = int((norm_x / 1000.0) * screen_w)
        pixel_y = int((norm_y / 1000.0) * screen_h)

        # Clamp within screen bounds
        pixel_x = max(0, min(pixel_x, screen_w - 1))
        pixel_y = max(0, min(pixel_y, screen_h - 1))

        # Check PyAutoGUI corner failsafe points: (0,0), (0, H-1), (W-1, 0), (W-1, H-1)
        # Inward offset by 1 pixel prevents agent self-tripping while preserving user corner slams
        if screen_w >= 3 and screen_h >= 3 and (pixel_x, pixel_y) in pyautogui.FAILSAFE_POINTS:
            if pixel_x == 0:
                pixel_x = 1
            elif pixel_x == screen_w - 1:
                pixel_x = screen_w - 2
            if pixel_y == 0:
                pixel_y = 1
            elif pixel_y == screen_h - 1:
                pixel_y = screen_h - 2

        return pixel_x, pixel_y

    def execute_single_action(
        self,
        action: dict,
        screen_size: tuple[int, int],
        prompt_confirm: bool = True,
    ) -> dict:
        """Execute an action with all safety checks enforced.

        Supports all Gemini Computer Use ENVIRONMENT_DESKTOP & ENVIRONMENT_BROWSER primitives.
        """
        if self.aborted:
            print("[ABORTED]: Execution stopped because the kill switch was triggered.")
            return {"status": "aborted"}

        if self.max_steps is not None and self.step_count >= self.max_steps:
            print(f"[LIMIT REACHED]: Maximum step limit of {self.max_steps} reached. Stopping.")
            return {"status": "step_limit_reached"}

        if not isinstance(action, dict) or not isinstance(action.get("args", {}), dict):
            return {"status": "invalid_action"}
        raw_name = action.get("name", "")
        canonical_key = str(raw_name).strip().lower().replace("-", "_")
        name = ACTION_ALIASES.get(canonical_key)
        args = action.get("args", {}) or {}

        if name is None:
            print(f"[UNSUPPORTED]: Action '{raw_name}' is not supported. Refusing unsafe fallback.")
            return {"status": "unsupported_action", "action": raw_name}

        # Missing or non-finite targets must never fall back to a center click.
        if name in COORD_ACTIONS or has_coordinates(args):
            if not has_coordinates(args):
                return {"status": "invalid_action", "error": "Missing target coordinates"}
            try:
                coords = extract_coordinates(args)
                if not all(math.isfinite(v) and 0 <= v <= 1000 for v in coords):
                    return {"status": "invalid_action", "error": "Invalid coordinates"}
                if ("x" in args or "y" in args) and not all(k in args and isinstance(args[k], (int, float)) and not isinstance(args[k], bool) for k in ("x", "y")):
                    return {"status": "invalid_action", "error": "Invalid coordinate pair"}
            except (TypeError, ValueError):
                return {"status": "invalid_action"}
        if name == "drag_and_drop" and extract_destination_coordinates(args) is None:
            return {"status": "invalid_action", "error": "Missing drag destination"}
        if name in {"press_key", "key_down", "key_up", "hotkey"}:
            keys = parse_hotkey_keys(args.get("keys", args.get("shortcut", []))) if name == "hotkey" else [normalize_key(args.get("key", ""))]
            if not keys or any(not pyautogui.isValidKey(k) for k in keys):
                return {"status": "invalid_action", "error": "Invalid key"}

        # Check Gemini safety_decision contract
        safety_decision = args.get("safety_decision")
        safety_ack = False
        if isinstance(safety_decision, dict):
            decision = str(safety_decision.get("decision", "")).lower()
            explanation = safety_decision.get("explanation", "Safety review required.")
            if decision == "block":
                print(f"[SAFETY BLOCKED]: {explanation}")
                return {"status": "blocked_by_safety", "action": name, "reason": explanation}
            if decision == "require_confirmation":
                print(f"[SAFETY CONFIRMATION REQUIRED]: {explanation}")
                prompt_confirm = True

        self.step_count += 1
        screen_w, screen_h = screen_size

        # Extract primary coordinates when required or explicitly supplied
        pixel_x, pixel_y = None, None
        norm_x, norm_y = None, None
        if name in COORD_ACTIONS or has_coordinates(args):
            norm_x, norm_y = extract_coordinates(args)
            pixel_x, pixel_y = self.denormalize_coordinates(norm_x, norm_y, screen_w, screen_h)

        # Extract drag destination coordinates cleanly
        dest_pixel: tuple[int, int] | None = None
        if name == "drag_and_drop":
            dest_norm = extract_destination_coordinates(args)
            if dest_norm is not None:
                dest_pixel = self.denormalize_coordinates(dest_norm[0], dest_norm[1], screen_w, screen_h)

        print("-" * 50)
        print(f"Action Request #{self.step_count}: {name}")
        if args.get("intent"):
            print(f"- Intent:                         {args['intent']}")
        if pixel_x is not None and pixel_y is not None:
            print(f"- Normalized coordinates (0-999): ({norm_x}, {norm_y})")
            print(f"- Target screen coordinate:       ({pixel_x}, {pixel_y}) on {screen_w}x{screen_h}")
        if dest_pixel is not None:
            print(f"- Drag destination coordinate:    {dest_pixel}")
        for k, v in args.items():
            if k not in COORDINATE_KEYS and k not in (
                "intent", "safety_decision", "end_x", "end_y",
                "destination_x", "destination_y", "to_x", "to_y",
                "end_coordinate", "end_point", "destination", "to",
            ):
                print(f"- {k}: {v}")
        print(f"- Dry-Run Mode:                   {'ENABLED (Simulation only)' if self.dry_run else 'OFF (LIVE)'}")

        # Guardrail 1: Dry-Run Mode Simulation
        if self.dry_run:
            sim_detail = self._simulate_action_description(name, args, pixel_x, pixel_y, dest_pixel)
            print(f"\n[DRY-RUN RESULT]: {sim_detail}")
            print("No real mouse movement or keyboard input was performed.")
            return {
                "status": "dry_run_success",
                "action": name,
                "target_pixel": (pixel_x, pixel_y) if pixel_x is not None else None,
                "destination_pixel": dest_pixel,
                "details": sim_detail,
            }

        # Guardrail 2: Interactive Confirmation Prompt (always enforced for safety_decision)
        if prompt_confirm:
            confirm_msg = self._build_confirm_message(name, args, pixel_x, pixel_y, dest_pixel)
            try:
                user_choice = input(f"\n{confirm_msg} (y/n): ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                user_choice = "n"

            if user_choice != "y":
                print("[CANCELLED]: User declined confirmation. No action executed.")
                return {"status": "user_cancelled", "action": name}

            if isinstance(safety_decision, dict) and str(safety_decision.get("decision", "")).lower() == "require_confirmation":
                safety_ack = True

        # Guardrail 3: Final check before physical execution
        if self.aborted:
            print("[ABORTED]: Kill switch activated prior to action execution.")
            return {"status": "aborted"}

        # Perform physical action with PyAutoGUI failsafe protection
        try:
            self._check_input()
            modifiers = [normalize_key(k) for k in args.get("modifiers", [])]
            repeat = args.get("repeat", 1)
            if type(repeat) is not int or not 1 <= repeat <= 20:
                raise ValueError("Invalid repeat count")
            if any(k not in {"ctrl", "alt", "shift"} for k in modifiers):
                raise ValueError("Invalid modifier")
            try:
                for key in modifiers:
                    self._held_keys.add(key)
                    pyautogui.keyDown(key)
                for _ in range(repeat):
                    self._check_input()
                    result = self._dispatch_physical_action(name, args, pixel_x, pixel_y, dest_pixel)
                    if result["status"] != "executed": break
            finally:
                for key in modifiers:
                    pyautogui.keyUp(key)
                    self._held_keys.discard(key)
            if safety_ack:
                result["safety_acknowledgement"] = True
            return result
        except pyautogui.FailSafeException:
            print("\n" + "!" * 60)
            print("[FAILSAFE TRIGGERED]: Mouse was moved to a screen corner! Aborted safely.")
            print("!" * 60)
            self.aborted = True
            self.release_inputs()
            return {"status": "failsafe_triggered"}
        except Exception as e:
            self.release_inputs()
            print(f"\n[ERROR]: Failed to execute action '{name}'.")
            return {"status": "error", "action": name, "error": "Input failed or foreground changed"}

    def _simulate_action_description(
        self,
        name: str,
        args: dict,
        pixel_x: int | None,
        pixel_y: int | None,
        dest_pixel: tuple[int, int] | None = None,
    ) -> str:
        """Return a human-readable simulation message for dry-run mode."""
        coord_str = f"at ({pixel_x}, {pixel_y})" if pixel_x is not None else ""

        if name == "click":
            return f"Would move mouse to ({pixel_x}, {pixel_y}) and left-click."
        if name == "right_click":
            return f"Would move mouse to ({pixel_x}, {pixel_y}) and right-click."
        if name == "double_click":
            return f"Would move mouse to ({pixel_x}, {pixel_y}) and double-click."
        if name == "triple_click":
            return f"Would move mouse to ({pixel_x}, {pixel_y}) and triple-click."
        if name == "middle_click":
            return f"Would move mouse to ({pixel_x}, {pixel_y}) and middle-click."
        if name == "mouse_down":
            return f"Would press and hold mouse button at ({pixel_x}, {pixel_y})."
        if name == "mouse_up":
            return f"Would release mouse button at ({pixel_x}, {pixel_y})."
        if name == "move":
            return f"Would move mouse cursor to ({pixel_x}, {pixel_y})."
        if name == "type":
            text = args.get("text", args.get("content", ""))
            extras = []
            if args.get("clear_before_typing"):
                extras.append("clear first")
            if args.get("press_enter"):
                extras.append("then press Enter")
            extra_str = f" ({', '.join(extras)})" if extras else ""
            return f"Would type text: \"{text}\"{' ' + coord_str if coord_str else ''}{extra_str}."
        if name == "press_key":
            key = normalize_key(args.get("key", args.get("keys", "enter")))
            return f"Would press key: '{key}'."
        if name == "key_down":
            key = normalize_key(args.get("key", "shift"))
            return f"Would hold down key: '{key}'."
        if name == "key_up":
            key = normalize_key(args.get("key", "shift"))
            return f"Would release key: '{key}'."
        if name == "hotkey":
            keys = parse_hotkey_keys(args.get("keys", args.get("shortcut", [])))
            return f"Would trigger key combination: {keys}."
        if name == "drag_and_drop":
            dest_str = str(dest_pixel) if dest_pixel is not None else "missing destination"
            return f"Would drag from ({pixel_x}, {pixel_y}) to {dest_str}."
        if name == "scroll":
            axis, clicks = compute_scroll_parameters(args)
            return f"Would scroll {axis} {'at (' + str(pixel_x) + ', ' + str(pixel_y) + ')' if pixel_x is not None else ''} by {clicks} unit(s)."
        if name == "wait":
            secs = float(args.get("seconds", args.get("duration", 1.0)))
            return f"Would wait {secs} second(s)."
        if name == "take_screenshot":
            return "Would capture fresh screenshot without UI input."
        return f"Would execute action '{name}' with args {args}."

    def _build_confirm_message(
        self,
        name: str,
        args: dict,
        pixel_x: int | None,
        pixel_y: int | None,
        dest_pixel: tuple[int, int] | None = None,
    ) -> str:
        """Build an accurate prompt confirmation question."""
        if name == "type":
            text = args.get("text", args.get("content", ""))
            return f"Proceed with typing '{text}'?"
        if name in ("press_key", "key_down", "key_up"):
            key = normalize_key(args.get("key", args.get("keys", "enter")))
            return f"Proceed with {name} '{key}'?"
        if name == "hotkey":
            keys = parse_hotkey_keys(args.get("keys", args.get("shortcut", [])))
            return f"Proceed with hotkey combination {keys}?"
        if name == "drag_and_drop":
            return f"Proceed with dragging from ({pixel_x}, {pixel_y}) to {dest_pixel}?"
        if pixel_x is not None and pixel_y is not None:
            return f"Proceed with real {name} at ({pixel_x}, {pixel_y})?"
        return f"Proceed with executing {name}?"

    def _type_text_safely(self, text: str) -> None:
        """Type ASCII via PyAutoGUI directly or fall back to clipboard paste for Unicode."""
        if not text:
            return
        if text.isascii() and "\n" not in text:
            for character in text:
                self._check_input()
                pyautogui.write(character, interval=0.02)
            return
        if pyperclip is not None:
            previous_clipboard = None
            try:
                previous_clipboard = pyperclip.paste()
            except Exception:
                previous_clipboard = None
            try:
                pyperclip.copy(text)
                self._check_input()
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.15)
            finally:
                if previous_clipboard is not None:
                    try:
                        pyperclip.copy(previous_clipboard)
                    except Exception:
                        pass
            return
        raise RuntimeError("Clipboard support is required for Unicode or multiline text")

    def _dispatch_physical_action(
        self,
        name: str,
        args: dict,
        pixel_x: int | None,
        pixel_y: int | None,
        dest_pixel: tuple[int, int] | None,
    ) -> dict:
        """Dispatch and physically execute the requested action."""
        if name == "click":
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.4)
            if self.aborted:
                return {"status": "aborted"}
            self._check_input()
            pyautogui.click(pixel_x, pixel_y)

        elif name == "right_click":
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.4)
            if self.aborted:
                return {"status": "aborted"}
            self._check_input()
            pyautogui.rightClick(pixel_x, pixel_y)

        elif name == "double_click":
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.4)
            if self.aborted:
                return {"status": "aborted"}
            self._check_input()
            pyautogui.doubleClick(pixel_x, pixel_y)

        elif name == "triple_click":
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.4)
            if self.aborted:
                return {"status": "aborted"}
            self._check_input()
            pyautogui.tripleClick(pixel_x, pixel_y)

        elif name == "middle_click":
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.4)
            if self.aborted:
                return {"status": "aborted"}
            self._check_input()
            pyautogui.middleClick(pixel_x, pixel_y)

        elif name == "mouse_down":
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.4)
            if self.aborted:
                return {"status": "aborted"}
            self._held_buttons.add("left")
            self._check_input()
            pyautogui.mouseDown(x=pixel_x, y=pixel_y, button="left")

        elif name == "mouse_up":
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.3)
            if self.aborted:
                return {"status": "aborted"}
            pyautogui.mouseUp(x=pixel_x, y=pixel_y, button="left")
            self._held_buttons.discard("left")

        elif name == "move":
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.4)

        elif name == "drag_and_drop":
            if dest_pixel is None:
                return {
                    "status": "error",
                    "action": name,
                    "error": "drag_and_drop missing destination coordinates (end_x/end_y).",
                }
            if pixel_x is not None and pixel_y is not None:
                pyautogui.moveTo(pixel_x, pixel_y, duration=0.4)
            if self.aborted:
                return {"status": "aborted"}
            self._held_buttons.add("left")
            try:
                self._check_input()
                origin = (pixel_x, pixel_y) if pixel_x is not None else pyautogui.position()
                pyautogui.mouseDown(button="left", _pause=False)
                for step in range(1, 31):
                    self._check_input()
                    point = tuple(round(origin[i] + (dest_pixel[i] - origin[i]) * step / 30) for i in (0, 1))
                    pyautogui.moveTo(*point, _pause=False)
                    time.sleep(.02)
            finally:
                self.release_inputs()

        elif name == "type":
            if pixel_x is not None and pixel_y is not None:
                pyautogui.click(pixel_x, pixel_y)
                time.sleep(0.1)

            if self.aborted:
                return {"status": "aborted"}

            if args.get("clear_before_typing"):
                self._check_input()
                pyautogui.hotkey("ctrl", "a")
                pyautogui.press("backspace")

            text = str(args.get("text", args.get("content", "")))
            self._type_text_safely(text)

            if args.get("press_enter"):
                self._check_input()
                pyautogui.press("enter")

        elif name == "press_key":
            key = normalize_key(args.get("key", args.get("keys", "enter")))
            pyautogui.press(key)

        elif name == "key_down":
            key = normalize_key(args.get("key", "shift"))
            pyautogui.keyDown(key)
            self._held_keys.add(key)

        elif name == "key_up":
            key = normalize_key(args.get("key", "shift"))
            pyautogui.keyUp(key)
            self._held_keys.discard(key)

        elif name == "hotkey":
            key_list = parse_hotkey_keys(args.get("keys", args.get("shortcut", [])))
            if not key_list:
                return {"status": "error", "action": name, "error": "hotkey called with empty key list."}
            pyautogui.hotkey(*key_list)

        elif name == "scroll":
            if pixel_x is not None and pixel_y is not None:
                pyautogui.moveTo(pixel_x, pixel_y, duration=0.3)
            axis, clicks = compute_scroll_parameters(args)
            self._check_input()
            if axis == "horizontal":
                pyautogui.hscroll(clicks)
            else:
                pyautogui.scroll(clicks)

        elif name == "wait":
            secs = float(args.get("seconds", args.get("duration", 1.0)))
            if not math.isfinite(secs) or not 0 <= secs <= 5:
                raise ValueError("Wait must be between zero and five seconds")
            deadline = time.monotonic() + secs
            while time.monotonic() < deadline:
                self._check_input()
                time.sleep(min(.05, max(0, deadline - time.monotonic())))

        elif name == "draw_path":
            points = args.get("points", [])
            if not 2 <= len(points) <= 200 or any(len(p) != 2 or any(type(n) is not int or not 0 <= n <= 999 for n in p) for p in points):
                raise ValueError("Invalid drawing path")
            width, height = (self.viewport.width, self.viewport.height) if self.viewport else pyautogui.size()
            mapped = [self.denormalize_coordinates(*point, width, height) for point in points]
            pyautogui.moveTo(*mapped[0])
            self._check_input()
            self._held_buttons.add("left")
            try:
                pyautogui.mouseDown(button="left")
                for point in mapped[1:]:
                    self._check_input()
                    pyautogui.moveTo(*point, duration=.05)
            finally:
                self.release_inputs()

        elif name == "take_screenshot":
            # Handled naturally by the capture step in the agent loop
            pass

        elif name == "capture_region":
            pass  # The task engine crops the full-resolution observation.

        elif name == "hold_key":
            keys = parse_hotkey_keys(args.get("keys", []))
            duration = float(args.get("seconds", 0))
            if not keys or any(not pyautogui.isValidKey(k) for k in keys) or not 0 <= duration <= 5:
                raise ValueError("Invalid bounded key hold")
            try:
                for key in keys:
                    self._held_keys.add(key)
                    pyautogui.keyDown(key)
                deadline = time.monotonic() + duration
                while time.monotonic() < deadline:
                    self._check_input()
                    time.sleep(.02)
            finally:
                self.release_inputs()

        print(f"Action '{name}' executed successfully.")
        return {
            "status": "executed",
            "action": name,
            "target_pixel": (pixel_x, pixel_y) if pixel_x is not None else None,
            "destination_pixel": dest_pixel,
        }
