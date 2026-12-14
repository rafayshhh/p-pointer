"""Opt-in atomic encrypted checkpoints. Never persists API keys or screenshots."""
import base64
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import uuid
from .config import atomic_json


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


class WindowsProtector:
    def _crypt(self, data, decrypt=False):
        if not hasattr(ctypes, "windll"):
            raise RuntimeError("Encrypted history requires Windows DPAPI")
        buffer = ctypes.create_string_buffer(data)
        source = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
        target = _Blob()
        api = ctypes.windll.crypt32
        fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
        fn.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
        fn.restype = wintypes.BOOL
        if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
            raise RuntimeError("Windows credential protection failed")
        try:
            return ctypes.string_at(target.data, target.size)
        finally:
            ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            ctypes.windll.kernel32.LocalFree(ctypes.cast(target.data, ctypes.c_void_p))

    def protect(self, data):
        return self._crypt(data)

    def unprotect(self, data):
        return self._crypt(data, True)


class CheckpointStore:
    def __init__(self, directory=".app-data/tasks", protector=None):
        self.directory = Path(directory)
        self.protector = protector or WindowsProtector()

    def _path(self, task_id):
        if len(task_id) != 32 or any(c not in "0123456789abcdef" for c in task_id):
            raise ValueError("Invalid task identifier")
        return self.directory / (task_id + ".json")

    def save(self, state):
        task_id = state.setdefault("id", uuid.uuid4().hex)
        data = json.dumps(state, ensure_ascii=False, allow_nan=False).encode("utf-8")
        atomic_json(self._path(task_id), {"version": 1, "encrypted": base64.b64encode(self.protector.protect(data)).decode("ascii")})
        return task_id

    def load(self, task_id):
        envelope = json.loads(self._path(task_id).read_text(encoding="utf-8"))
        if envelope.get("version") != 1:
            raise ValueError("Unsupported checkpoint version")
        state = json.loads(self.protector.unprotect(base64.b64decode(envelope["encrypted"], validate=True)))
        if state.get("id") != task_id:
            raise ValueError("Checkpoint identity mismatch")
        return state

    def history(self):
        records = []
        for path in sorted(self.directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                state = self.load(path.stem)
                records.append({k: state.get(k) for k in ("id", "instruction", "status", "actions", "updated", "outputs")})
            except (ValueError, KeyError, RuntimeError, OSError):
                continue
        return records
