"""Test script for Step 2: Screen capture validation."""

import os
from src.screen import capture_screen


def main():
    print("=" * 50)
    print("P-Pointer: Step 2 Screen Capture Test")
    print("=" * 50)

    output_file = "screenshots/current_screen.png"
    result = capture_screen(output_file)

    print(f"Screenshot successfully captured!")
    print(f"- Saved path:      {result['path']}")
    print(f"- Image size:      {result['image_size'][0]}x{result['image_size'][1]} pixels")
    print(f"- Logical size:    {result['logical_size'][0]}x{result['logical_size'][1]} points")
    print(f"- Scaling factor:  {result['scale_factors'][0]:.2f}x (horizontal), {result['scale_factors'][1]:.2f}x (vertical)")

    if os.path.exists(output_file):
        file_size_kb = os.path.getsize(output_file) / 1024
        print(f"- File size:       {file_size_kb:.1f} KB")
        print("\nSUCCESS: Screenshot is saved and ready for the next step.")
    else:
        print("\nERROR: File was not found on disk.")


if __name__ == "__main__":
    main()
