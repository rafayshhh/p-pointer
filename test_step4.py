"""Test script for Step 4: Single Action Execution & Safety Guardrails."""

import sys
import pyautogui
from src.screen import capture_screen
from src.executor import ActionExecutor


def test_dry_run_and_step_limit():
    """Verify dry-run mode and maximum step limit."""
    print("=" * 60)
    print("TEST 1: Dry-Run Mode & Step Limit Validation")
    print("=" * 60)

    screenshot = capture_screen("screenshots/step4_test.png")
    # Use logical size so mouse coordinates map accurately across display scaling
    logical_size = screenshot["logical_size"]

    test_action = {
        "name": "click",
        "args": {"coordinate": [500, 500]},  # Test list format parsing
    }

    with ActionExecutor(dry_run=True, max_steps=1) as executor:
        print("\n--- Executing Step 1 (Should simulate safely) ---")
        result1 = executor.execute_single_action(test_action, logical_size)
        assert result1["status"] == "dry_run_success", "Dry run failed!"

        print("\n--- Attempting Step 2 (Should be blocked by max step limit) ---")
        result2 = executor.execute_single_action(test_action, logical_size)
        assert result2["status"] == "step_limit_reached", "Step limit was not enforced!"

    print("\n[PASSED] Test 1: Dry-run, list-coordinate parsing, and step limit protections verified!")


def test_interactive_mode():
    """Allow user to test real mouse click with confirmation prompt."""
    print("\n" + "=" * 60)
    print("TEST 2: Live Action Execution (Harmless Notepad Target)")
    print("=" * 60)
    print("Guardrails active:")
    print("  1. Emergency Kill Switch: Press 'Esc' at any time to abort immediately.")
    print("  2. PyAutoGUI Failsafe:    Slam mouse to any corner of the screen to abort.")
    print("  3. Confirmation Prompt:   Will require typing 'y' before any mouse move.")
    print("  4. Maximum Step Limit:    Capped at 1 action.")

    screenshot = capture_screen("screenshots/step4_notepad.png")
    logical_size = screenshot["logical_size"]

    test_action = {
        "name": "click",
        "args": {"x": 500, "y": 500},
    }

    with ActionExecutor(dry_run=False, max_steps=1) as executor:
        result = executor.execute_single_action(test_action, logical_size, prompt_confirm=True)
        print(f"\nExecution result: {result['status']}")


def main():
    test_dry_run_and_step_limit()

    # Check if user passed --interactive
    if "--interactive" in sys.argv:
        test_interactive_mode()
    else:
        print("\n" + "-" * 60)
        print("To test live mouse movement with the confirmation prompt, run:")
        print("  .\\venv\\Scripts\\python.exe test_step4.py --interactive")
        print("-" * 60)


if __name__ == "__main__":
    main()
