"""Unit tests for src/screen.py."""

import os
import tempfile
import unittest
from PIL import Image
from src.screen import capture_screen, image_to_png_bytes, image_to_base64


class TestScreenCapture(unittest.TestCase):
    """Tests for screen capture utilities, geometry, and encoding helpers."""

    def test_capture_screen_in_memory(self):
        result = capture_screen(output_path=None)
        self.assertIsNone(result["path"])
        self.assertIsInstance(result["image"], Image.Image)
        self.assertGreater(result["image_size"][0], 0)
        self.assertGreater(result["image_size"][1], 0)
        self.assertGreater(result["logical_size"][0], 0)
        self.assertGreater(result["logical_size"][1], 0)
        self.assertGreater(result["scale_factors"][0], 0)
        self.assertGreater(result["scale_factors"][1], 0)

    def test_capture_screen_to_temp_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "capture.png")
            result = capture_screen(output_path=test_path)
            self.assertEqual(result["path"], test_path)
            self.assertTrue(os.path.exists(test_path))
            self.assertGreater(os.path.getsize(test_path), 0)

    def test_auto_create_nested_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            nested_path = os.path.join(tmpdir, "nested", "dir", "screen.png")
            capture_screen(output_path=nested_path)
            self.assertTrue(os.path.exists(nested_path))

    def test_image_encoding_helpers(self):
        img = Image.new("RGB", (8, 8), color=(255, 0, 0))
        png_bytes = image_to_png_bytes(img)
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        b64_str = image_to_base64(img)
        self.assertIsInstance(b64_str, str)
        self.assertGreater(len(b64_str), 10)


if __name__ == "__main__":
    unittest.main()
