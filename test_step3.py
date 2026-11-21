"""Test script for Step 3: Gemini Computer Use Integration."""

import os
import sys
from src.screen import capture_screen
from src.agent import request_action, get_api_key
from src.executor import extract_coordinates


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
    instruction = (
        "Look at the screen screenshot. Find the Windows Start button or taskbar "
        "and return a single click action to click it."
    )
    print(f"\n[3/3] Sending screenshot to Gemini (gemini-3.8-flash)...")
    print(f"Instruction: \"{instruction}\"")
    print("Waiting for Gemini response...")

    try:
        result = request_action(
            screenshot_path=screenshot_result["path"],
            instruction=instruction,
        )

        print("\n" + "=" * 60)
        print("GEMINI RESPONSE RECEIVED")
        print("=" * 60)

        if result["text"]:
            print(f"\nModel Explanation / Intent:\n{result['text'].strip()}\n")

        actions = result["actions"]
        if actions:
            print(f"Received {len(actions)} proposed action(s):")
            for idx, action in enumerate(actions, start=1):
                name = action["name"]
                args = action["args"]
                print(f"  Action #{idx}: {name}")
                for k, v in args.items():
                    print(f"    - {k}: {v}")

                # Safely extract and map normalized coordinates to logical screen points
                norm_x, norm_y = extract_coordinates(args)
                pixel_x = int((norm_x / 1000.0) * log_w)
                pixel_y = int((norm_y / 1000.0) * log_h)
                print(f"    -> Mapped to mouse coordinate: X={pixel_x}, Y={pixel_y}")
        else:
            print("No tool action returned. Model returned text only.")

        print("\nSAFETY CHECK: No actual mouse movement or click was performed.")
        print("SUCCESS: Step 3 test complete.")

    except Exception as e:
        print(f"\nAPI Request Error: {e}")
        print("Please check your internet connection and API key permissions.")


if __name__ == "__main__":
    main()
