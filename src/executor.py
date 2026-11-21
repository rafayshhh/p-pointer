"""Action execution engine and safety guardrails for P-Pointer."""

import sys
import pyautogui
from pynput import keyboard

# Enable PyAutoGUI fail-safe: Moving the mouse to any corner raises FailSafeException
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.2


def extract_coordinates(args: dict) -> tuple[float, float]:
    """Robustly extract normalized coordinates (0-999) from model arguments.

    Handles varied API action formats:
    - Direct 'x' and 'y' keys: {'x': 100, 'y': 200}
    - Coordinate list: {'coordinate': [x, y]} or {'coordinates': [x, y]}
    - Point tuple/list: {'point': [x, y]}
    - Fallback: (500.0, 500.0) with an explicit warning.
    """
    if "x" in args and "y" in args:
        try:
            return float(args["x"]), float(args["y"])
        except (ValueError, TypeError):
            pass

    for key in ("coordinate", "coordinates", "point", "location"):
        val = args.get(key)
        if isinstance(val, (list, tuple)) and len(val) >= 2:
            try:
                return float(val[0]), float(val[1])
            except (ValueError, TypeError):
                pass

    print("[WARN]: Could not find explicit coordinates in action arguments. Defaulting to center (500, 500).")
    return 500.0, 500.0


class ActionExecutor:
    """Manages safe action execution with kill-switches and dry-run guardrails."""

    def __init__(self, dry_run: bool = True, max_steps: int = 1):
        self.dry_run = dry_run
        self.max_steps = max_steps
        self.step_count = 0
        self.aborted = False
        self._listener = None
        self._start_kill_switch_listener()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()

    def _start_kill_switch_listener(self):
        """Start a background keyboard listener for the Esc key."""
        def on_press(key):
            if key == keyboard.Key.esc:
                print("\n" + "!" * 60)
                print("[EMERGENCY KILL SWITCH TRIGGERED]: Esc pressed! Halting immediately.")
                print("!" * 60)
                self.aborted = True
                return False  # Stop listener

        try:
            self._listener = keyboard.Listener(on_press=on_press)
            self._listener.daemon = True
            self._listener.start()
        except Exception as e:
            print(f"[WARN]: Could not start keyboard hook for Esc kill-switch: {e}")

    def stop(self):
        """Stop background listeners cleanly."""
        if self._listener and self._listener.is_alive():
            try:
                self._listener.stop()
            except Exception:
                pass

    def denormalize_coordinates(self, norm_x: float, norm_y: float, screen_w: int, screen_h: int) -> tuple[int, int]:
        """Convert Gemini's 0-999 normalized grid into actual screen pixels."""
        pixel_x = int((norm_x / 1000.0) * screen_w)
        pixel_y = int((norm_y / 1000.0) * screen_h)
        # Clamp within screen bounds
        pixel_x = max(0, min(pixel_x, screen_w - 1))
        pixel_y = max(0, min(pixel_y, screen_h - 1))
        return pixel_x, pixel_y

    def execute_single_action(
        self,
        action: dict,
        screen_size: tuple[int, int],
        prompt_confirm: bool = True,
    ) -> dict:
        """Execute exactly one action with all safety checks enforced.

        Args:
            action: Dict with 'name' and 'args' (e.g., {'name': 'click', 'args': {'x': 500, 'y': 300}}).
            screen_size: (logical_width, logical_height) of the target screen.
            prompt_confirm: Whether to ask user before clicking in live mode.

        Returns:
            Dict containing execution outcome status.
        """
        if self.aborted:
            print("[ABORTED]: Execution stopped because the kill switch was triggered.")
            return {"status": "aborted"}

        if self.step_count >= self.max_steps:
            print(f"[LIMIT REACHED]: Maximum step limit of {self.max_steps} reached. Stopping.")
            return {"status": "step_limit_reached"}

        self.step_count += 1
        name = action.get("name", "click")
        args = action.get("args", {})

        screen_w, screen_h = screen_size

        # Extract normalized coordinates using flexible parser
        norm_x, norm_y = extract_coordinates(args)
        pixel_x, pixel_y = self.denormalize_coordinates(norm_x, norm_y, screen_w, screen_h)

        print("-" * 50)
        print(f"Action Request #{self.step_count}: {name}")
        print(f"- Normalized coordinates (0-999): ({norm_x}, {norm_y})")
        print(f"- Target screen coordinate:       ({pixel_x}, {pixel_y}) on {screen_w}x{screen_h}")
        print(f"- Dry-Run Mode:                   {'ENABLED (Simulation only)' if self.dry_run else 'OFF (LIVE)'}")

        # Guardrail 1: Dry-Run Mode
        if self.dry_run:
            print(f"\n[DRY-RUN RESULT]: Would move to ({pixel_x}, {pixel_y}) and click.")
            print("No real mouse movement or click was performed.")
            return {
                "status": "dry_run_success",
                "target_pixel": (pixel_x, pixel_y),
                "action": name,
            }

        # Guardrail 2: Interactive Confirmation Prompt
        if prompt_confirm:
            try:
                user_choice = input(f"\nProceed with real click at ({pixel_x}, {pixel_y})? (y/n): ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                user_choice = "n"

            if user_choice != "y":
                print("[CANCELLED]: User declined confirmation. No action executed.")
                return {"status": "user_cancelled"}

        # Guardrail 3: Final check before physical move
        if self.aborted:
            print("[ABORTED]: Kill switch activated prior to click.")
            return {"status": "aborted"}

        # Perform physical action with PyAutoGUI failsafe protection
        try:
            print(f"\nMoving mouse smoothly to ({pixel_x}, {pixel_y})...")
            pyautogui.moveTo(pixel_x, pixel_y, duration=0.6)

            if self.aborted:
                print("[ABORTED]: Kill switch activated during mouse movement.")
                return {"status": "aborted"}

            print(f"Clicking at ({pixel_x}, {pixel_y})...")
            pyautogui.click(pixel_x, pixel_y)
            print("Click executed successfully.")

            return {
                "status": "executed",
                "target_pixel": (pixel_x, pixel_y),
                "action": name,
            }
        except pyautogui.FailSafeException:
            print("\n" + "!" * 60)
            print("[FAILSAFE TRIGGERED]: Mouse was moved to a screen corner! Aborted safely.")
            print("!" * 60)
            self.aborted = True
            return {"status": "failsafe_triggered"}
