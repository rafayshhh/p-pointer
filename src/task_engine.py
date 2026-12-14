"""Single-action observe/act/verify engine with explicit outcome and bounded execution."""
from dataclasses import dataclass, asdict
import hashlib
import math
import time
import uuid
from datetime import datetime, timezone
from threading import Event
from queue import SimpleQueue

from .providers import ProviderError
from .screen import capture_screen, image_to_png_bytes
from .windows import foreground, same_window, point_in_window


@dataclass(frozen=True)
class Budget:
    actions: int = 100
    seconds: float = 900
    tokens: int = 100000
    max_stale_seconds: float = 90

    def __post_init__(self):
        if any(not math.isfinite(v) or v <= 0 for v in (self.actions, self.seconds, self.tokens, self.max_stale_seconds)):
            raise ValueError("Budgets must be positive")


@dataclass
class TaskResult:
    status: str
    actions: int
    message: str
    usage: dict
    task_id: str = ""


class TaskEngine:
    def __init__(self, provider, executor, allowed_windows, budget=None, capture=capture_screen,
                 window=foreground, verify_window=same_window, confirm=None, event=None,
                 verify_outcome=None, verify_target=point_in_window, store=None, resume_state=None,
                 screenshot_width=1600, screenshot_dir=None, inspect_focus=None):
        self.provider, self.executor = provider, executor
        self.allowed_windows = tuple(t.casefold() for t in allowed_windows if t.strip())
        if not self.allowed_windows:
            raise ValueError("At least one permitted window title is required")
        self.budget = budget or Budget()
        self.capture, self.window, self.verify_window = capture, window, verify_window
        self.confirm = confirm or (lambda action: False)
        self.event = event or (lambda event: None)
        self.verify_outcome = verify_outcome
        self.verify_target = verify_target
        self.cancelled = Event()
        self.running = Event()
        self.running.set()
        self.status = "idle"
        self.store, self.resume_state = store, resume_state
        self.screenshot_width, self.screenshot_dir = screenshot_width, screenshot_dir
        self.state = dict(resume_state or {})
        self.state.setdefault("id", uuid.uuid4().hex)
        self.state.setdefault("records", [])
        self._started_at = None
        self._prior_elapsed = float(self.state.get("elapsed", 0))
        self._prior_tokens = sum(self.state.get("usage", {}).get(k, 0) for k in ("input_tokens", "output_tokens"))
        self._prior_usage = dict(self.state.get("usage", {}))
        self.revisions = SimpleQueue()
        self.inspect_focus = inspect_focus
        ledger = getattr(provider, "ledger", None)
        if self.store and ledger is not None:
            ledger.on_change = self._checkpoint

    def revise(self, instruction):
        if not instruction.strip(): raise ValueError("Revision instruction required")
        self.revisions.put(instruction.strip())

    def undo_last(self):
        records = self.state.get("records", [])
        if not records or records[-1].get("action") not in {"type", "draw_path", "drag_and_drop"} or records[-1].get("status") != "executed":
            raise ValueError("No supported reversible action is available")
        self.revise("The user requests undo of the last text/drawing operation. Inspect application state and use its supported Undo command once; verify visually.")

    def _checkpoint(self, **updates):
        self.state.update(updates)
        self.state.update(status=self.status, updated=datetime.now(timezone.utc).isoformat())
        if self._started_at is not None:
            self.state["elapsed"] = self._prior_elapsed + time.monotonic() - self._started_at
        self.state["usage"] = {key: self._prior_usage.get(key, 0) + value for key, value in asdict(self.provider.usage).items()}
        router = getattr(self.provider, "router", None)
        if router is not None and isinstance(getattr(router.settings, "authorized_providers", None), set):
            self.state["authorized_providers"] = sorted(router.settings.authorized_providers)
        ledger = getattr(self.provider, "ledger", None)
        if ledger is not None and hasattr(ledger, "snapshot"):
            self.state["billing"] = ledger.snapshot()
        if self.store: self.store.save(self.state)

    def pause(self):
        self.running.clear()
        self.executor.release_inputs()
        self.status = "paused"

    def resume(self):
        self.running.set()

    def cancel(self):
        self.cancelled.set()
        self.running.set()
        self.provider.cancel()
        self.executor.aborted = True
        self.executor.release_inputs()

    def takeover(self):
        self.cancel()

    def _observe(self):
        target = self.window()
        if not any(t in target.title.casefold() for t in self.allowed_windows):
            raise PermissionError("Foreground application is not permitted; bring an allowed window forward")
        shot = self.capture(output_path=None)
        if not self.verify_window(target):
            raise PermissionError("Foreground changed during capture")
        image = shot["image"].copy()
        image.thumbnail((self.screenshot_width, self.screenshot_width))
        self._image_size = image.size
        context = getattr(self.provider, "observation_context", None)
        if callable(context):
            cursor = shot.get("cursor")
            if cursor:
                cursor = (cursor[0] * image.width / shot["image"].width, cursor[1] * image.height / shot["image"].height)
            context(target.title, cursor)
        self.executor.viewport = shot.get("viewport")
        if self.screenshot_dir:
            from pathlib import Path
            path = Path(self.screenshot_dir) / self.state["id"]
            path.mkdir(parents=True, exist_ok=True)
            image.save(path / (str(time.time_ns()) + ".png"))
        return target, shot, image_to_png_bytes(image), time.monotonic()

    def run(self, instruction):
        if not instruction.strip():
            raise ValueError("Instruction required")
        start = time.monotonic()
        self._started_at = start
        count, unchanged = int(self.state.get("actions", 0)), 0
        self.status = "running"
        message = ""
        try:
            if self.resume_state:
                if sorted(self.state.get("allowed_windows", [])) != sorted(self.allowed_windows):
                    raise PermissionError("Resume must preserve the permitted-window scope")
                original = self.state.get("instruction", "")
                instruction = original + "\nResume from this fresh observation. Previous action outcome may be uncertain; never replay blindly. " + \
                    str(self.state.get("records", [])[-8:])
            else:
                self.state["instruction"] = instruction
            self._checkpoint(allowed_windows=list(self.allowed_windows), actions=count)
            if count >= self.budget.actions or self._prior_elapsed >= self.budget.seconds or self._prior_tokens >= self.budget.tokens:
                self.status = "partially_completed"
                return TaskResult(self.status, count, "Saved task budget exhausted", asdict(self.provider.usage), self.state["id"])
            if self.cancelled.is_set() or self.executor.aborted:
                self.status = "cancelled"
                return TaskResult(self.status, 0, "Cancelled before observation", asdict(self.provider.usage))
            target, shot, png, observed = self._observe()
            reply = self.provider.start(instruction + "\nCurrent permitted foreground title: " + target.title, png)
            while True:
                if self.cancelled.is_set() or self.executor.aborted:
                    self.status = "cancelled"
                    break
                if self._prior_elapsed + time.monotonic() - start >= self.budget.seconds or count >= self.budget.actions:
                    self.status, message = "partially_completed", "Action or time budget exhausted"
                    break
                usage = self.provider.usage
                if self._prior_tokens + usage.input_tokens + usage.output_tokens >= self.budget.tokens:
                    self.status, message = "partially_completed", "Token budget exhausted"
                    break
                if self.running.is_set() and not self.revisions.empty():
                    revision = self.revisions.get()
                    target, shot, png, observed = self._observe()
                    self.state["instruction"] += "\nUser revision: " + revision
                    update = getattr(self.provider, "revise", None)
                    reply = update(revision, png) if callable(update) else self.provider.start(self.state["instruction"], png)
                    self._checkpoint()
                    continue
                if not self.running.is_set():
                    while not self.running.wait(.1):
                        if self._prior_elapsed + time.monotonic() - start >= self.budget.seconds:
                            break
                    if self.cancelled.is_set():
                        continue
                    if self._prior_elapsed + time.monotonic() - start >= self.budget.seconds:
                        self.status, message = "partially_completed", "Time budget exhausted while paused"
                        break
                    # Never replay a pre-pause action against a changed desktop.
                    target, shot, png, observed = self._observe()
                    if not reply.calls:
                        self.status, message = "blocked", "Resume requires a new task"
                        break
                    reply = self.provider.submit([{"id": cid, "result": {
                        "status": "not_executed", "reason": "Paused; replan from fresh screenshot",
                        "foreground_title": target.title}} for cid, _ in reply.calls], png)
                    self.status = "running"
                    continue
                self.event({"type": "progress", "text": reply.text, "actions": count, "usage": asdict(usage)})
                if not reply.calls:
                    evidence = self.verify_outcome(shot, reply.text) if self.verify_outcome else False
                    self.status = "completed" if evidence is True else "partially_completed" if count else "blocked"
                    message = reply.text or "No action returned; outcome unverified"
                    break
                if len(reply.calls) != 1:
                    self.status, message = "blocked", "Provider returned an action batch; no actions executed"
                    break
                call_id, action = reply.calls[0]
                if self.inspect_focus and action.action in {"type", "hotkey", "press_key", "key_down", "hold_key"}:
                    try: control = self.inspect_focus()
                    except Exception: control = None
                    if control is not None and control.password:
                        raise PermissionError("Credential field detected; human input required")
                if action.target_window.casefold() != target.title.casefold():
                    raise PermissionError("Action target does not match observed foreground title")
                if not self.verify_window(target):
                    raise PermissionError("Foreground changed while planning")
                points = []
                if action.x is not None:
                    points.append((action.x, action.y))
                if action.end_x is not None and action.end_y is not None:
                    points.append((action.end_x, action.end_y))
                points.extend(action.points or [])
                width, height = shot["logical_size"]
                from .geometry import Viewport
                viewport = shot.get("viewport") or Viewport(0, 0, width, height)
                mapped = [viewport.to_desktop(x, y) for x, y in points]
                if not all(self.verify_target(target, point) for point in mapped):
                    raise PermissionError("Pointer target belongs to a different application")
                if time.monotonic() - observed > self.budget.max_stale_seconds:
                    raise PermissionError("Screenshot expired; request a fresh plan")
                self.event({"type": "action", "intent": action.intent, "expected_result": action.expected_result})
                # All physical actions require review: semantics cannot be trusted to a model classifier.
                if not self.executor.dry_run and not self.confirm(action):
                    self.status, message = "blocked", "Action declined or human takeover required"
                    break
                if self.cancelled.is_set() or not self.running.is_set():
                    continue
                if self._prior_elapsed + time.monotonic() - start >= self.budget.seconds or time.monotonic() - observed > self.budget.max_stale_seconds:
                    self.status, message = "blocked", "Time or observation budget expired during confirmation"
                    break
                if not self.verify_window(target):
                    raise PermissionError("Foreground changed during confirmation")
                def input_guard():
                    if not (self.running.is_set() and not self.cancelled.is_set() and self.verify_window(target)
                            and all(self.verify_target(target, point) for point in mapped)): return False
                    if self.inspect_focus and action.action in {"type", "hotkey", "press_key", "key_down", "hold_key"}:
                        try: focused = self.inspect_focus()
                        except Exception: focused = None
                        if focused is not None and focused.password: return False
                    return True
                self.executor.focus_guard = input_guard
                count += 1
                self._checkpoint(pending={"intent": action.intent, "expected_result": action.expected_result}, actions=count)
                if action.action in {"capture_region", "cursor_position"}:
                    result = {"status": "executed", "cursor": shot.get("cursor")}
                    if result["cursor"]:
                        result["cursor"] = [result["cursor"][i] * self._image_size[i] / shot["image"].size[i] for i in (0, 1)]
                    if action.action == "capture_region":
                        box = Viewport(0, 0, *shot["image"].size).crop_box(action.region)
                        detail = shot["image"].crop(box)
                        detail.thumbnail((self.screenshot_width, self.screenshot_width))
                        receiver = getattr(self.provider, "executor", None) or self.provider
                        receiver.detail_image = image_to_png_bytes(detail)
                        result["region"] = action.region
                else:
                    result = self.executor.execute_single_action(action.executor_action(), shot["logical_size"], prompt_confirm=False)
                result["safety_acknowledgement"] = not self.executor.dry_run
                self.state["records"].append({"action": action.action, "intent": action.intent, "status": result["status"], "expected": action.expected_result})
                self.state["records"] = self.state["records"][-20:]
                self._checkpoint(actions=count, pending=None)
                if self.executor.dry_run:
                    self.status, message = "dry_run_complete", "Validated one proposed action; desktop unchanged"
                    break
                if result["status"] != "executed":
                    self.status = "cancelled" if self.cancelled.is_set() or self.executor.aborted else "blocked"
                    message = "Desktop action did not execute: " + result["status"]
                    break
                # Observe even after the last budgeted action, preserving evidence of actual state.
                target, shot, next_png, observed = self._observe()
                changed = hashlib.sha256(png).digest() != hashlib.sha256(next_png).digest()
                observational = action.action in {"take_screenshot", "capture_region", "cursor_position", "move", "wait"}
                unchanged = 0 if changed else unchanged + (0 if observational else 1)
                self.event({"type": "observation", "changed": changed, "image": shot["image"]})
                if unchanged >= 3:
                    self.status, message = "blocked", "Three actions produced no visible change; human inspection required"
                    break
                png = next_png
                if count >= self.budget.actions or self._prior_elapsed + time.monotonic() - start >= self.budget.seconds:
                    self.status, message = "partially_completed", "Action or time budget exhausted"
                    break
                reply = self.provider.submit([{"id": call_id, "result": {
                    "status": result["status"], "screen_changed": changed,
                    "safety_acknowledgement": result["safety_acknowledgement"],
                    "cursor": result.get("cursor"),
                    "expected_result_to_verify": action.expected_result,
                    "foreground_title": target.title}}], png)
        except PermissionError as exc:
            self.status, message = "blocked", str(exc)
        except ProviderError as exc:
            self.status = "cancelled" if self.cancelled.is_set() else "blocked"
            message = str(exc)
        except Exception:
            self.status, message = "failed", "Task failed; inspect local configuration and retry"
        finally:
            self.executor.release_inputs()
            self._checkpoint(actions=count)
        return TaskResult(self.status, count, message, self.state["usage"], self.state["id"])
