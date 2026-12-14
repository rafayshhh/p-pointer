"""Explicit capture/desktop geometry, including negative monitor origins."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Viewport:
    left: int
    top: int
    width: int
    height: int

    def __post_init__(self):
        if self.width < 1 or self.height < 1: raise ValueError("Empty viewport")

    def to_desktop(self, x, y):
        if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1000 for v in (x, y)):
            raise ValueError("Invalid normalized coordinate")
        return self.left + min(self.width - 1, int(x / 1000 * self.width)), self.top + min(self.height - 1, int(y / 1000 * self.height))

    def crop_box(self, region):
        x0, y0, x1, y1 = region
        if not 0 <= x0 < x1 <= 1000 or not 0 <= y0 < y1 <= 1000:
            raise ValueError("Invalid region")
        return (int(x0 / 1000 * self.width), int(y0 / 1000 * self.height),
                max(1, int(x1 / 1000 * self.width)), max(1, int(y1 / 1000 * self.height)))


def enable_dpi_awareness():
    import sys
    if sys.platform != "win32": return
    import ctypes
    try:
        api = ctypes.windll.user32
        api.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        api.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        api.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        api.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        api.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass
