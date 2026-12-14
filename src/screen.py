"""Screen capture and display geometry utility for P-Pointer."""

import base64
import io
import os
import sys
from PIL import Image, ImageGrab
from .geometry import enable_dpi_awareness, Viewport
enable_dpi_awareness()
import pyautogui

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    # Configure 64-bit function signatures to prevent handle truncation
    user32.GetThreadDesktop.argtypes = [wintypes.DWORD]
    user32.GetThreadDesktop.restype = wintypes.HDESK

    user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.OpenInputDesktop.restype = wintypes.HDESK

    user32.SetThreadDesktop.argtypes = [wintypes.HDESK]
    user32.SetThreadDesktop.restype = wintypes.BOOL

    user32.CloseDesktop.argtypes = [wintypes.HDESK]
    user32.CloseDesktop.restype = wintypes.BOOL

    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def _ensure_interactive_desktop():
    """Attach the current thread to the active user desktop on Windows.

    Returns:
        tuple (h_input, h_prev) handles for cleanup, or (None, None).
    """
    if sys.platform != "win32":
        return None, None
    try:
        tid = kernel32.GetCurrentThreadId()
        h_prev = user32.GetThreadDesktop(tid)
        # DESKTOP_ALL_ACCESS = 0x01FF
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
        if h_prev:
            user32.SetThreadDesktop(h_prev)
        if h_input:
            user32.CloseDesktop(h_input)
    except Exception:
        pass


def image_to_png_bytes(image: Image.Image) -> bytes:
    """Encode a PIL Image as PNG bytes in memory."""
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def image_to_base64(image: Image.Image) -> str:
    """Encode a PIL Image as a base64 PNG string."""
    return base64.b64encode(image_to_png_bytes(image)).decode("utf-8")


def capture_screen(output_path: str | None = "screenshots/current_screen.png") -> dict:
    """Capture a screenshot of the entire desktop and optionally save it.

    Args:
        output_path: Path where the screenshot image should be saved, or None for in-memory capture.

    Returns:
        dict containing file path, PIL Image, image dimensions, logical dimensions, and scale info.
    """
    if output_path:
        directory = os.path.dirname(output_path)
        if directory and not os.path.exists(directory):
            os.makedirs(directory, exist_ok=True)

    screenshot = None
    logical_width, logical_height = 0, 0
    h_input, h_prev = _ensure_interactive_desktop()
    try:
        try:
            screenshot = ImageGrab.grab()
        except OSError as e:
            raise RuntimeError(
                f"Failed to capture screen: {e}. Ensure the Windows display is active, "
                "the workstation is unlocked, and the current session has desktop access."
            ) from e

        # Query logical screen size while still attached to the active desktop
        logical_width, logical_height = pyautogui.size()

        if output_path:
            screenshot.save(output_path, format="PNG")
    finally:
        _restore_desktop(h_input, h_prev)

    if screenshot is None:
        raise RuntimeError("Failed to capture screenshot from active display.")

    img_width, img_height = screenshot.size
    scale_x = img_width / logical_width if logical_width > 0 else 1.0
    scale_y = img_height / logical_height if logical_height > 0 else 1.0

    return {
        "path": output_path,
        "image": screenshot,
        "image_size": (img_width, img_height),
        "logical_size": (logical_width, logical_height),
        "scale_factors": (scale_x, scale_y),
    }


class DesktopCapture:
    """Physical-pixel capture with explicit geometry. No capture until called."""
    def __init__(self, all_monitors=False, monitor=1):
        self.all_monitors, self.monitor = all_monitors, monitor

    def __call__(self, output_path=None):
        import mss
        enable_dpi_awareness()
        with mss.mss() as capture:
            index = 0 if self.all_monitors else self.monitor
            if not 0 <= index < len(capture.monitors): raise ValueError("Monitor unavailable")
            bounds = capture.monitors[index]
            image = Image.frombytes("RGB", (bounds["width"], bounds["height"]), capture.grab(bounds).rgb)
        viewport = Viewport(bounds["left"], bounds["top"], bounds["width"], bounds["height"])
        if output_path:
            from pathlib import Path
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path)
        position = pyautogui.position()
        return {"path": output_path, "image": image, "image_size": image.size,
                "logical_size": image.size, "scale_factors": (1., 1.), "viewport": viewport,
                "cursor": (position.x - viewport.left, position.y - viewport.top)}
