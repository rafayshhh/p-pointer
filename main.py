"""CLI entrypoint and multi-step Computer Use agent loop for P-Pointer."""

import argparse
from datetime import datetime
import logging
import os
import sys
import time

from src.agent import ComputerUseSession, get_default_model, get_default_thinking_level
from src.executor import ActionExecutor
from src.screen import capture_screen, image_to_png_bytes


def _setup_logger(log_dir: str | None = "logs") -> logging.Logger:
    """Create a session logger writing to logs/ (git-ignored) and returning logger."""
    logger = logging.getLogger("p_pointer")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            log_path = os.path.join(log_dir, f"session_{timestamp}.log")
            fh = logging.FileHandler(log_path, encoding="utf-8")
            fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
            logger.addHandler(fh)
        else:
            logger.addHandler(logging.NullHandler())
    return logger


def run_agent_loop(
    instruction: str,
    dry_run: bool = True,
    auto_approve: bool = False,
    max_steps: int = 5,
    model: str | None = None,
    thinking_level: str | None = None,
    delay: float = 0.8,
    save_screenshots: bool = False,
    log_dir: str | None = "logs",
    session_factory=ComputerUseSession,
    capture_fn=capture_screen,
    executor_factory=ActionExecutor,
) -> dict:
    """Run the Observe -> Reason -> Guarded Execute -> Observe Computer Use loop."""
    logger = _setup_logger(log_dir=log_dir)
    active_model = get_default_model(model)
    active_thinking = get_default_thinking_level(thinking_level)

    print("=" * 60)
    print("P-Pointer Autonomous Desktop Agent")
    print("=" * 60)
    print(f"- Model:          {active_model} (thinking={active_thinking})")
    print(f"- Mode:           {'DRY-RUN (Simulation)' if dry_run else 'LIVE EXECUTION'}")
    print(f"- Confirmation:   {'AUTO-APPROVE (safety_decision still prompts)' if auto_approve else 'PROMPT PER ACTION'}")
    print(f"- Max steps:      {max_steps}")
    print(f"- Instruction:    {instruction}")
    print("- Guardrails:     Esc kill-switch & corner failsafe ACTIVE")
    print("=" * 60)
    logger.info("Session started | model=%s | dry_run=%s | max_steps=%s", active_model, dry_run, max_steps)

    shot_path = "screenshots/turn_0.png" if save_screenshots else None
    capture = capture_fn(output_path=shot_path)
    logical_size = capture["logical_size"]
    img_bytes = image_to_png_bytes(capture["image"])

    session = session_factory(model=active_model, thinking_level=active_thinking)
    response = session.start(instruction=instruction, screenshot_bytes=img_bytes)

    prompt_confirm = not auto_approve
    terminal_statuses = {
        "aborted",
        "failsafe_triggered",
        "step_limit_reached",
        "blocked_by_safety",
        "user_cancelled",
    }

    steps_executed = 0
    final_status = "completed"

    with executor_factory(dry_run=dry_run, max_steps=max_steps) as executor:
        turn = 0
        while True:
            turn += 1
            print(f"\n=== Turn {turn} ===")
            if response.get("text"):
                print(f"[Model]: {response['text']}")

            actions = response.get("actions") or []
            if not actions:
                if response.get("errors"):
                    print(f"[API Errors]: {response['errors']}")
                    final_status = "api_error"
                else:
                    print("\n[UNVERIFIED]: No further actions; task outcome needs verification.")
                    final_status = "partially_completed" if steps_executed else "blocked"
                break

            if len(actions) > 1:
                final_status = "blocked_action_batch"
                break

            action_results = []
            halt_loop = False

            for action in actions:
                outcome = executor.execute_single_action(
                    action=action,
                    screen_size=logical_size,
                    prompt_confirm=prompt_confirm,
                )
                steps_executed = executor.step_count
                logger.info("Action %s -> %s", action.get("name"), outcome.get("status"))
                action_results.append({
                    "call_id": action.get("id") or "",
                    "name": action.get("name") or "",
                    "result": outcome,
                })

                if outcome.get("status") in terminal_statuses:
                    final_status = outcome["status"]
                    halt_loop = True
                    break

            if halt_loop:
                break

            if dry_run:
                print("\n[DRY-RUN]: Stopping after simulated turn (screen state unchanged).")
                print("Re-run with --live to execute multi-step feedback loops.")
                final_status = "dry_run_complete"
                break

            if executor.step_count >= max_steps:
                print(f"\n[LIMIT REACHED]: Completed {max_steps} action(s). Stopping safely.")
                final_status = "step_limit_reached"
                break

            if delay > 0:
                time.sleep(delay)

            if executor.aborted:
                print("[ABORTED]: Esc kill-switch triggered before next capture.")
                final_status = "aborted"
                break

            next_path = f"screenshots/turn_{turn}.png" if save_screenshots else None
            next_capture = capture_fn(output_path=next_path)
            logical_size = next_capture["logical_size"]
            next_bytes = image_to_png_bytes(next_capture["image"])

            response = session.send_function_results(
                action_results=action_results,
                screenshot_bytes=next_bytes,
            )

    logger.info("Session ended | status=%s | steps=%d", final_status, steps_executed)
    return {
        "status": final_status,
        "steps_executed": steps_executed,
        "final_text": response.get("text", ""),
        "interaction_id": getattr(session, "interaction_id", None),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="P-Pointer: supervised Windows desktop control with Gemini, Claude or OpenAI."
    )
    parser.add_argument(
        "instruction",
        nargs="?",
        help="Natural-language instruction for the desktop task.",
    )
    parser.add_argument("--provider", choices=["gemini", "claude", "openai"], default="gemini")
    parser.add_argument("--allow-window", action="append", default=[], help="Allowed foreground title substring; repeat for multiple windows")
    parser.add_argument("--max-seconds", type=float, default=900)
    parser.add_argument("--max-tokens", type=int, default=100000)
    parser.add_argument("--photoshop", action="store_true", help="Add physical Photoshop workflow guidance")
    parser.add_argument("--gui", action="store_true", help="Open the optional PySide6 interface")
    parser.add_argument("--start-delay", type=float, default=5, help="Seconds to restore the permitted foreground before capture")
    parser.add_argument("--config", help="Validated settings JSON with model profiles and explicit provider consent")
    parser.add_argument("--native", action="store_true", help="Use native computer tools with an explicitly selected compatible model")
    parser.add_argument("--stream", action="store_true", help="Stream public provider text")
    parser.add_argument("--max-usd", type=float, help="Local request-admission spending limit (not an account billing cap)")
    parser.add_argument("--reserve-usd", type=float, default=.25, help="Conservative per-request reservation")
    parser.add_argument("--history", action="store_true", help="Opt into DPAPI-encrypted task checkpoints")
    parser.add_argument("--resume", help="Resume an encrypted task ID; preserves cumulative budgets")
    parser.add_argument("--all-monitors", action="store_true", help="Capture and control the full virtual desktop")
    parser.add_argument("--list-windows", action="store_true", help="List visible windows without capturing")
    parser.add_argument("--list-models", action="store_true", help="Query selected provider's model catalog without screenshots")
    parser.add_argument("--verify-output", action="append", default=[], help="Inspect a user-specified output file before completion review")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Execute real mouse and keyboard inputs (default is safe dry-run simulation).",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="Deprecated legacy option; rejected by the guarded engine.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=100,
        help="Maximum number of actions allowed per session (default: 100).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Provider model ID (otherwise uses the provider's environment setting).",
    )
    parser.add_argument(
        "--thinking-level",
        choices=["low", "medium", "high", "xhigh"],
        default=None,
        help="Legacy Gemini native-session setting; not used by custom vision tools.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.8,
        help="Legacy-loop delay; the guarded engine observes each action immediately.",
    )
    parser.add_argument(
        "--save-screenshots",
        action="store_true",
        help="Opt into local screenshot persistence.",
    )
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()
    if args.list_windows:
        from src.windows import discover
        for window in discover(): print(f"{window.handle}: {window.title}")
        return 0
    if args.list_models:
        from src.providers import Session
        session = Session(args.provider, args.model or "catalog-only")
        for model in session.models(): print(model)
        return 0
    if args.gui:
        from src.desktop_ui import launch
        return launch()
    if args.max_steps < 1:
        parser.error("--max-steps must be at least 1.")

    instruction = args.instruction or ("Resume saved task" if args.resume else None)
    if not instruction:
        try:
            instruction = input("Enter instruction for P-Pointer: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 1
    if not instruction:
        print("Error: An instruction is required.")
        return 1

    try:
        from src.config import Settings, ModelProfile, load_settings
        from src.runtime import Runtime
        from src.photoshop import WORKFLOW
        settings = load_settings(args.config) if args.config else Settings(
            profiles={"selected": ModelProfile(provider=args.provider,
                model=args.model or (get_default_model() if args.provider == "gemini" else os.getenv({"openai": "OPENAI_MODEL", "claude": "ANTHROPIC_MODEL"}[args.provider], "")),
                mode="native" if args.native else "custom")}, selected="selected",
            authorized_providers={args.provider}, allowed_windows=args.allow_window,
            max_actions=args.max_steps, max_seconds=args.max_seconds, max_tokens=args.max_tokens,
            max_usd=args.max_usd, reserve_per_request_usd=args.reserve_usd, persist_history=args.history,
            capture_all_monitors=args.all_monitors, stream=args.stream, save_screenshots=args.save_screenshots)
        if not settings.allowed_windows:
            parser.error("Specify --allow-window for each permitted application title")
        if args.auto_approve:
            parser.error("The guarded engine requires review of physical actions; --auto-approve is legacy-only")
        if args.photoshop:
            instruction += "\n" + WORKFLOW
        def confirm(action):
            print(f"\n{action.intent}\nExpected: {action.expected_result}\nTarget: {action.target_window}")
            print(action.model_dump(exclude_none=True))
            approved = input("Approve this physical action? [y/N] ").strip().lower() == "y"
            if approved:
                print("Restore the permitted target window within 5 seconds.")
                time.sleep(5)
            return approved
        if not 0 <= args.start_delay <= 30:
            parser.error("--start-delay must be between 0 and 30 seconds")
        # Validate credentials/dependencies before observing or uploading the screen.
        def progress(event):
            if event.get("type") == "route": print(f"Route: {event['role']} → {event['provider']} / {event['model']}")
            elif event.get("type") == "plan": print("Milestones: " + "; ".join(event["plan"]["milestones"]))
            elif event.get("text") or event.get("intent"): print(event.get("text") or event["intent"])
        runtime = Runtime(settings, creative=args.photoshop, event=progress, resume_id=args.resume)
        def verify(shot, message):
            from src.verification import inspect_output
            for path in args.verify_output: print(inspect_output(path))
            return input("Inspect the application and outputs. Does the requested outcome fully match? [y/N] ").strip().lower() == "y"
        print(f"Restore the permitted target window; capture starts in {args.start_delay:g} seconds.")
        time.sleep(args.start_delay)
        with ActionExecutor(dry_run=not args.live, max_steps=settings.max_actions) as executor:
            engine = runtime.engine(executor, confirm=confirm, event=progress,
                                    verify_outcome=verify if args.live else None)
            summary = engine.run(instruction)
        print(f"\nSession: {summary.status}; actions={summary.actions}; {summary.message}")
        return 0 if summary.status in {"completed", "dry_run_complete"} else 2
    except ValueError as e:
        print(f"\n[!] Configuration Error:\n{e}")
        return 1
    except Exception:
        print("\n[ERROR]: Check provider configuration and installed dependencies.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
