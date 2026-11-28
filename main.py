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
    logger.info("Session started | model=%s | dry_run=%s | max_steps=%s | goal=%s", active_model, dry_run, max_steps, instruction)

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
                logger.info("Turn %d model text: %s", turn, response["text"])

            actions = response.get("actions") or []
            if not actions:
                if response.get("errors"):
                    print(f"[API Errors]: {response['errors']}")
                    final_status = "api_error"
                else:
                    print("\n[DONE]: Agent completed without requesting further UI actions.")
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
        description="P-Pointer: Safe Autonomous Windows Desktop Agent powered by Gemini Computer Use."
    )
    parser.add_argument(
        "instruction",
        nargs="?",
        help="Natural-language instruction for the desktop task.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Execute real mouse and keyboard inputs (default is safe dry-run simulation).",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="Skip per-action y/n confirmation in --live mode (Gemini safety_decision still prompts).",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=5,
        help="Maximum number of actions allowed per session (default: 5).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Gemini model override (default: GEMINI_MODEL or gemini-4-hydrogen).",
    )
    parser.add_argument(
        "--thinking-level",
        choices=["low", "medium", "high", "xhigh"],
        default=None,
        help="Reasoning depth for Gemini 4 Computer Use (default: medium).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.8,
        help="Delay in seconds after executing an action before re-capturing screen (default: 0.8).",
    )
    parser.add_argument(
        "--save-screenshots",
        action="store_true",
        help="Save per-turn PNG screenshots into screenshots/ for debugging.",
    )
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()
    if args.max_steps < 1:
        parser.error("--max-steps must be at least 1.")

    instruction = args.instruction
    if not instruction:
        try:
            instruction = input("Enter instruction for P-Pointer: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 1
    if not instruction:
        print("Error: An instruction is required.")
        return 1

    try:
        summary = run_agent_loop(
            instruction=instruction,
            dry_run=not args.live,
            auto_approve=args.auto_approve,
            max_steps=args.max_steps,
            model=args.model,
            thinking_level=args.thinking_level,
            delay=args.delay,
            save_screenshots=args.save_screenshots,
        )
        print(f"\nSession Summary: status={summary['status']}, steps={summary['steps_executed']}")
        return 0
    except ValueError as e:
        print(f"\n[!] Configuration Error:\n{e}")
        return 1
    except Exception as e:
        print(f"\n[ERROR]: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
