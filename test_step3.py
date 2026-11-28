"""Test script for Step 3: Gemini Computer Use Integration (Interactions API)."""

import sys
from src.screen import capture_screen
from src.agent import request_action, get_api_key, get_default_model
from src.executor import extract_coordinates, has_coordinates, ActionExecutor


def main():
    print("=" * 60)
    print("P-Pointer: Step 3 Gemini Computer Use Test")
    print("=" * 60)

    # 1. Check API Key
    try:
        api_key = get_api_key()
        masked_key = api_key[:4] + "..." + api_key[-4:] if len(api_key) > 8 else "***"
        print(f"[1/3] Gemini API key found in .env ({masked_key})")
    except ValueError as e:
        print("\n[!] Configuration Needed:")
        print(e)
        print("\nPlease add your real Gemini API key to .env and run this test again.")
        sys.exit(1)

    # 2. Capture a fresh screenshot
    print("\n[2/3] Taking a fresh screenshot...")
    screenshot_result = capture_screen("screenshots/step3_test.png")
    img_w, img_h = screenshot_result["image_size"]
    log_w, log_h = screenshot_result["logical_size"]
    print(f"Captured: {screenshot_result['path']}")
    print(f"- Image size:    {img_w}x{img_h} pixels")
    print(f"- Logical size:  {log_w}x{log_h} points (used for mouse control)")

    # 3. Request action from Gemini
    active_model = get_default_model()
    instruction = (
        "Look at the screen screenshot. Find the Windows Start button or taskbar "
        "and return a single click action to click it."
    )
    print(f"\n[3/3] Sending screenshot to Gemini ({active_model})...")
    print(f"Instruction: \"{instruction}\"")
    print("Waiting for Gemini response...")

    try:
        result = request_action(
            screenshot_path=screenshot_result["path"],
            instruction=instruction,
            model=active_model,
        )

        print("\n" + "=" * 60)
        print("GEMINI RESPONSE RECEIVED")
        print("=" * 60)
        print(f"Interaction ID: {result.get('interaction_id')} | Status: {result.get('status')}")

        if result["text"]:
            print(f"\nModel Explanation / Intent:\n{result['text'].strip()}\n")

        actions = result["actions"]
        if actions:
            print(f"Received {len(actions)} proposed action(s):")
            with ActionExecutor(dry_run=True) as executor:
                for idx, action in enumerate(actions, start=1):
                    name = action["name"]
                    args = action["args"]
                    print(f"  Action #{idx}: {name} (call_id={action.get('id')})")
                    for k, v in args.items():
                        print(f"    - {k}: {v}")

                    if has_coordinates(args):
                        norm_x, norm_y = extract_coordinates(args)
                        pixel_x, pixel_y = executor.denormalize_coordinates(norm_x, norm_y, log_w, log_h)
                        print(f"    -> Mapped to mouse coordinate: X={pixel_x}, Y={pixel_y}")
        else:
            print("No tool action returned.")
            if result.get("errors"):
                print(f"API Errors: {result['errors']}")

        print("\nSAFETY CHECK: No actual mouse movement or click was performed.")
        print("SUCCESS: Step 3 test complete.")

    except Exception as e:
        print(f"\nAPI Request Error: {e}")
        print("Please check your internet connection and API key permissions.")
        sys.exit(1)


if __name__ == "__main__":
    main()
