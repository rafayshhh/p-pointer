"""Shared CLI/UI assembly for routed, budgeted and optionally recoverable tasks."""
from .billing import SpendLedger
from .routing import Router
from .workflow import Workflow
from .persistence import CheckpointStore
from .task_engine import Budget, TaskEngine
from .screen import DesktopCapture
from decimal import Decimal


class Runtime:
    def __init__(self, settings, creative=False, event=None, resume_id=None):
        self.settings = settings
        self.store = CheckpointStore() if settings.persist_history else None
        if resume_id and not self.store: raise ValueError("Enable encrypted history to resume a saved task")
        self.state = self.store.load(resume_id) if resume_id else None
        if self.state and set(self.state.get("authorized_providers", [])) != settings.authorized_providers:
            raise ValueError("Resume requires the original provider authorization scope")
        billing = self.state.get("billing", {}) if self.state else {}
        # A request interrupted by a crash may already have been billed remotely.
        restored = Decimal(str(billing.get("spent_usd", 0))) + Decimal(str(billing.get("reserved_usd", 0)))
        self.ledger = SpendLedger(settings.max_usd, restored)
        self.router = Router(settings, event=event, ledger=self.ledger)
        # Missing keys / unauthorized routes fail before a screenshot is captured.
        self.router.select("executor")
        self.router.select("planner", frozenset({"text", "tools"}))
        self.provider = Workflow(self.router, creative=creative, event=event)

    def engine(self, executor, confirm=None, event=None, verify_outcome=None, **dependencies):
        from .accessibility import focused_control
        return TaskEngine(self.provider, executor, self.settings.allowed_windows,
            Budget(self.settings.max_actions, self.settings.max_seconds, self.settings.max_tokens),
            capture=dependencies.pop("capture", DesktopCapture(self.settings.capture_all_monitors)),
            confirm=confirm, event=event, verify_outcome=verify_outcome, store=self.store,
            resume_state=self.state, screenshot_width=self.settings.screenshot_width,
            screenshot_dir="screenshots" if self.settings.save_screenshots else None,
            inspect_focus=dependencies.pop("inspect_focus", focused_control), **dependencies)
