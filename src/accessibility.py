"""Read-only UI Automation targeting. Values and password contents are never read."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Control:
    name: str
    control_type: int
    pid: int
    password: bool
    bounds: tuple[int, int, int, int]


def focused_control():
    import comtypes
    comtypes.CoInitialize()
    try:
        from pywinauto.uia_defines import IUIA
        element = IUIA().iuia.GetFocusedElement()
        password = bool(element.CurrentIsPassword)
        rect = element.CurrentBoundingRectangle
        return Control("[protected]" if password else element.CurrentName, element.CurrentControlType,
                       element.CurrentProcessId, password, (rect.left, rect.top, rect.right, rect.bottom))
    finally:
        comtypes.CoUninitialize()


def named_controls(window, name):
    """Find exact accessible names without invoking them or scraping values."""
    from pywinauto import Desktop
    result = []
    for control in Desktop(backend="uia").window(handle=window.handle).descendants(title=name)[:100]:
        element = control.element_info.element
        if element.CurrentProcessId != window.pid or element.CurrentIsPassword: continue
        rect = control.rectangle()
        result.append(Control(name, element.CurrentControlType, window.pid, False,
                              (rect.left, rect.top, rect.right, rect.bottom)))
    return result


def grounded_click(control, viewport, window_title):
    from .actions import DesktopAction
    left, top, right, bottom = control.bounds
    if control.password or left >= right or top >= bottom: raise ValueError("Control is not targetable")
    x, y = (left + right) / 2 - viewport.left, (top + bottom) / 2 - viewport.top
    if not 0 <= x < viewport.width or not 0 <= y < viewport.height: raise ValueError("Control is outside the captured viewport")
    return DesktopAction(action="click", intent="Select accessible control: " + control.name,
        expected_result="Control becomes selected or activates", target_window=window_title,
        x=min(999, round(x / viewport.width * 1000)), y=min(999, round(y / viewport.height * 1000)))
