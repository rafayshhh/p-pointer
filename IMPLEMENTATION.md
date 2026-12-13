# P-Pointer 2.0 implementation checklist

Baseline: clean working tree at `883847f`; 28 offline tests passed on 2026-12-13.
Existing source, diagnostics, tests, dependencies, local documentation and history inspected.

## Verified checkpoints
- [x] Repository inspection and baseline.
- [x] Provider-independent action contract; custom vision adapters for three providers (offline verified).
- [x] Guarded single-action engine, cancellation, pause/replan/resume, action/time/token budgets.
- [x] Windows foreground/process and pointer ownership checks; held-input cleanup (offline verified).
- [x] Photoshop brief and critique guidance (not live-validated Photoshop expertise).
- [x] Opt-in recording and transcription UI; programmatic speech synthesis (live audio untested).
- [x] Optional responsive Qt control center; broader premium UI requirements remain pending.
- [x] Expanded offline tests and public setup/acceptance/security documentation.
- [ ] Live acceptance tests A–G (record each result separately).
- [x] Commit and synchronize this tested foundation milestone (`b60a21a`, pushed to `origin/main`).

## Remaining scope (do not imply completion)
Native OpenAI/Claude computer tools, automatic role routing, provider streaming,
hard monetary reservation, persisted resume, multi-monitor actuation, UI Automation,
Adobe hybrid integration, asset generation, realtime voice and Gemini Live require
separate verified implementations. Custom vision tools are not native computer use.

## Verification notes

- Baseline: 28 offline tests. Expanded suite: 55 passing tests, including SDK contracts, strict actions,
  focus/target ownership, cancellation, evidence-only completion, token budgets,
  voice opt-in and Qt worker responsiveness.
- Official installed SDKs expose Responses, Messages, Interactions and Audio methods.
- `pip check`: no broken requirements. PySide6 imports successfully.
- No API credentials present in the inspected project/environment.
- Notepad launch through the desktop helper failed with an expired continuation;
  fresh window discovery returned no targetable Notepad. No physical input claimed.
- Photoshop not detected in checked locations. See ACCEPTANCE.md for A–G status.
- Qt rendered offscreen for inspection; this is not a physical desktop acceptance test.

## Findings
The old loop mistakes no actions for completion, executes batches against stale
screenshots, logs prompts, and does not validate foreground identity. Coordinate
extraction defaults malformed targets to screen center. Held inputs are not cleaned
up on stop. Unicode fallback silently drops characters when clipboard is missing.
Existing Gemini Interactions API and gemini-4-hydrogen examples match current
Google documentation; preserve that compatibility surface.
