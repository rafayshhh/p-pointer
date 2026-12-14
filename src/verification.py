"""Independent output evidence. Never accepts a model's completion claim alone."""
from pathlib import Path
import hashlib
import struct
from PIL import Image


def inspect_output(path, expected_size=None, expected_text=None, modified_after=None):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.stat().st_size == 0: raise ValueError("Output is empty or not a file")
    if modified_after is not None and path.stat().st_mtime < modified_after:
        raise ValueError("Output predates the task")
    result = {"path": str(path), "bytes": path.stat().st_size}
    if path.suffix.casefold() in {".png", ".jpg", ".jpeg", ".webp", ".psd", ".psb"}:
        with Image.open(path) as image:
            result.update(width=image.width, height=image.height, format=image.format)
            if expected_size and image.size != tuple(expected_size): raise ValueError("Unexpected output dimensions")
            image.verify()
    if path.suffix.casefold() in {".psd", ".psb"}:
        # Validate PSD header, not layer editability; that needs Photoshop/PSD structure inspection.
        with path.open("rb") as stream: header = stream.read(26)
        if header[:4] != b"8BPS" or struct.unpack(">H", header[4:6])[0] not in (1, 2):
            raise ValueError("Invalid Photoshop document header")
        result["editable_layers_verified"] = False
    if expected_text is not None:
        actual = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        if actual != expected_text.replace("\r\n", "\n"): raise ValueError("Saved text differs from expected content")
        result["text_matches"] = True
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""): digest.update(block)
    result["sha256"] = digest.hexdigest()
    return result


def contrast_ratio(first, second):
    def luminance(color):
        if len(color) != 3 or any(not 0 <= c <= 255 for c in color): raise ValueError("Invalid RGB")
        c = [v / 255 for v in color]
        c = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c]
        return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]
    a, b = sorted((luminance(first), luminance(second)))
    return (b + .05) / (a + .05)


def layout_issues(canvas, boxes, margin=0):
    width, height = canvas
    issues = []
    for name, (left, top, right, bottom) in boxes.items():
        if left >= right or top >= bottom: issues.append(f"{name}: invalid bounds")
        if left < margin or top < margin or right > width - margin or bottom > height - margin:
            issues.append(f"{name}: outside safe margins")
    return issues
