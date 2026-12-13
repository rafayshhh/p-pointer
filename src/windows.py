"""Small Win32 foreground identity API. No shell execution or automatic focus stealing."""
from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import sys


@dataclass(frozen=True)
class Window:
    handle: int
    title: str
    pid: int


def foreground() -> Window:
    if sys.platform != "win32":
        raise RuntimeError("Physical desktop execution requires Windows")
    api = ctypes.windll.user32
    api.GetForegroundWindow.restype = wintypes.HWND
    api.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    api.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    hwnd = api.GetForegroundWindow()
    if not hwnd:
        raise RuntimeError("No foreground window")
    text = ctypes.create_unicode_buffer(api.GetWindowTextLengthW(hwnd) + 1)
    api.GetWindowTextW(hwnd, text, len(text))
    pid = wintypes.DWORD()
    api.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return Window(int(hwnd), text.value, pid.value)


def same_window(expected: Window) -> bool:
    actual = foreground()
    return actual.handle == expected.handle and actual.pid == expected.pid


def point_in_window(expected: Window, point: tuple[int, int]) -> bool:
    """Reject pointer targets owned by a different process, even while focus matches."""
    if sys.platform != "win32":
        return False
    api = ctypes.windll.user32
    api.WindowFromPoint.argtypes = [wintypes.POINT]
    api.WindowFromPoint.restype = wintypes.HWND
    api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    handle = api.WindowFromPoint(wintypes.POINT(*point))
    pid = wintypes.DWORD()
    if handle:
        api.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    return bool(handle) and pid.value == expected.pid
