# P-Pointer 2.0 foundation delivery — 2026-12-13

This milestone does not fulfill the entire 15-phase specification. It establishes
tested provider-independent execution and makes the outstanding scope explicit.

Implementation commit: `b60a21a` — pushed to `origin/main` after fetching and
verifying that the remote had no newer commits. No force push or history rewrite.

## Changes

- Added strict provider-neutral desktop actions and official-SDK custom vision
  adapters for Claude, OpenAI and Gemini; preserved the original native Gemini API.
- Added a guarded single-action task engine with foreground/process/pointer checks,
  fresh observations, pause/replan/resume, cancellation and bounded budgets.
- Removed malformed-coordinate center-click fallback and false automatic completion;
  stopped logging goals/model text; added held-input cleanup and Unicode fail-closed behavior.
- Added physical Photoshop brief/workflow guidance; no creative result is claimed.
- Added optional Qt control center, explicit voice recording/transcription and a
  programmatic speech-synthesis API; optional Windows credential storage.
- Added architecture, security, configuration and acceptance documentation.

## Verification actually performed

| Check | Result |
|---|---|
| Baseline offline tests | 28 passed |
| Expanded offline suite | 55 passed |
| Python compileall | Passed |
| pip dependency consistency | Passed; no broken requirements |
| SDK method availability | OpenAI 3.68.0, Anthropic 1.17.0, Google GenAI 3.6.1 loaded; required methods exist |
| UI lifecycle/responsiveness | Offscreen Qt tests passed; no startup capture/microphone; worker does not block event loop |
| UI appearance | Rendered offscreen and visually inspected; explicit Segoe UI loading fixed missing glyphs |
| Physical Notepad acceptance | Blocked: desktop helper launch failed, no targetable Notepad returned on reinspection |
| Live provider API tasks | Blocked: no provider API keys configured |
| Photoshop acceptance B–D | Blocked: Photoshop not detected in checked locations, credentials/assets absent |
| Live voice/revision | Blocked: credentials/Photoshop absent; microphone was not activated |

No mocked call is counted as physical input. No PSD, poster or advertisement was
created. No live screenshot was uploaded to an AI provider during development.

## Models and configuration

The guarded engine uses **custom tools**, not native Claude/OpenAI computer-use
schemas. Select an account-available vision/function-calling model with
`ANTHROPIC_MODEL` or `OPENAI_MODEL`. The Gemini CLI retains `gemini-4-hydrogen`,
verified against current Google documentation. Audio defaults are `gpt-transcribe`
and `gpt-4o-mini-tts`, checked against current OpenAI documentation.

Configure keys via environment variables/.env or the optional Windows credential
store. Launch the target manually, supply `--allow-window`, run dry-run first, then
use supervised `--live`. See README for commands and privacy implications.

## Performance and limits

Screenshots are resized to fit 1600 × 1000, kept off disk in the new path and sent
only to the selected provider. Claude history drops older image payloads while
preserving tool-result ordering. Hash comparison detects repeated unchanged screens;
it does not omit necessary verification images. Qt requests run in worker threads.

Remaining work includes native Claude/OpenAI computer tools, routing by role and
cost, dollar reservations, streaming, persisted task recovery, context summarization,
multi-monitor/DPI validation, UI Automation, native launch/focus management, Adobe
hybrid precision, asset generation, deeper Photoshop perception, realtime/VAD/full
voice conversation, and the remaining premium UI features. See IMPLEMENTATION.md.

All live A–G evidence is tracked in ACCEPTANCE.md. The full product must not be
represented as complete until these features and real workflows are verified.
