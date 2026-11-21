"""Screen capture and display geometry utility for P-Pointer."""

import os
import sys
from PIL import ImageGrab
import pyautogui

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes


def _ensure_interactive_desktop():
    """Attach the current thread to the active user desktop on Windows.

    Returns:
        tuple (h_input, h_prev) handles for cleanup, or (None, None).
    """
    if sys.platform != "win32":
        return None, None
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        tid = kernel32.GetCurrentThreadId()
        h_prev = user32.GetThreadDesktop(tid)
        h_input = user32.OpenInputDesktop(0, False, 0x01FF)
        if h_input:
            user32.SetThreadDesktop(h_input)
            return h_input, h_prev
    except Exception:
        pass
    return None, None


def _restore_desktop(h_input, h_prev):
    """Restore the previous desktop handle and close the input desktop handle."""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        if h_prev:
            user32.SetThreadDesktop(h_prev)
        if h_input:
            user32.CloseDesktop(h_input)
    except Exception:
        pass


def capture_screen(output_path="screenshots/current_screen.png"):
    """Capture a screenshot of the entire desktop and save it.

    Args:
        output_path: Path where the screenshot image should be saved.

    Returns:
        dict containing file path, image dimensions, logical dimensions, and scale info.
    """
    directory = os.path.dirname(output_path)
    if directory and not os.path.exists(directory):
        os.makedirs(directory, exist_ok=True)

    screenshot = None
    h_input, h_prev = _ensure_interactive_desktop()
    try:
        screenshot = ImageGrab.grab()
        screenshot.save(output_path, format="PNG")
    finally:
        _restore_desktop(h_input, h_prev)

    if screenshot is None:
        raise RuntimeError("Failed to capture screenshot from active display.")

    logical_width, logical_height = pyautogui.size()
    img_width, img_height = screenshot.size
    scale_x = img_width / logical_width if logical_width > 0 else 1.0
    scale_y = img_height / logical_height if logical_height > 0 else 1.0

    return {
        "path": output_path,
        "image_size": (img_width, img_height),
        "logical_size": (logical_width, logical_height),
        "scale_factors": (scale_x, scale_y),
    }
