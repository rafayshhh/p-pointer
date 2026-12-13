"""Single-action observe/act/verify engine with explicit outcome and bounded execution."""
from dataclasses import dataclass, asdict
import hashlib
import math
import time
from threading import Event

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


class TaskEngine:
    def __init__(self, provider, executor, allowed_windows, budget=None, capture=capture_screen,
                 window=foreground, verify_window=same_window, confirm=None, event=None,
                 verify_outcome=None, verify_target=point_in_window):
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
        image.thumbnail((1600, 1000))
        return target, shot, image_to_png_bytes(image), time.monotonic()

    def run(self, instruction):
        if not instruction.strip():
            raise ValueError("Instruction required")
        start = time.monotonic()
        count, unchanged = 0, 0
        self.status = "running"
        message = ""
        try:
            if self.cancelled.is_set() or self.executor.aborted:
                self.status = "cancelled"
                return TaskResult(self.status, 0, "Cancelled before observation", asdict(self.provider.usage))
            target, shot, png, observed = self._observe()
            reply = self.provider.start(instruction + "\nCurrent permitted foreground title: " + target.title, png)
            while True:
                if self.cancelled.is_set() or self.executor.aborted:
                    self.status = "cancelled"
                    break
                if time.monotonic() - start >= self.budget.seconds or count >= self.budget.actions:
                    self.status, message = "partially_completed", "Action or time budget exhausted"
                    break
                usage = self.provider.usage
                if usage.input_tokens + usage.output_tokens >= self.budget.tokens:
                    self.status, message = "partially_completed", "Token budget exhausted"
                    break
                if not self.running.is_set():
                    while not self.running.wait(.1):
                        if time.monotonic() - start >= self.budget.seconds:
                            break
                    if self.cancelled.is_set():
                        continue
                    if time.monotonic() - start >= self.budget.seconds:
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
                mapped = [(int(x / 1000 * width), int(y / 1000 * height)) for x, y in points]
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
                if time.monotonic() - start >= self.budget.seconds or time.monotonic() - observed > self.budget.max_stale_seconds:
                    self.status, message = "blocked", "Time or observation budget expired during confirmation"
                    break
                if not self.verify_window(target):
                    raise PermissionError("Foreground changed during confirmation")
                self.executor.focus_guard = lambda: (self.running.is_set() and not self.cancelled.is_set()
                    and self.verify_window(target) and all(self.verify_target(target, point) for point in mapped))
                result = self.executor.execute_single_action(action.executor_action(), shot["logical_size"], prompt_confirm=False)
                count += 1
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
                unchanged = 0 if changed else unchanged + 1
                self.event({"type": "observation", "changed": changed, "image": shot["image"]})
                if unchanged >= 3:
                    self.status, message = "blocked", "Three actions produced no visible change; human inspection required"
                    break
                png = next_png
                if count >= self.budget.actions or time.monotonic() - start >= self.budget.seconds:
                    self.status, message = "partially_completed", "Action or time budget exhausted"
                    break
                reply = self.provider.submit([{"id": call_id, "result": {
                    "status": result["status"], "screen_changed": changed,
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
        return TaskResult(self.status, count, message, asdict(self.provider.usage))
