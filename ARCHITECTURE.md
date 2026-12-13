# Architecture and security boundaries

`main.py` selects a provider explicitly, then starts `TaskEngine`. `Session` lazily
loads the official SDK and sends the latest observation through a custom
`desktop_action` tool. The Pydantic contract rejects extra fields, invalid types,
non-finite/out-of-range coordinates and missing action-specific arguments.
`ActionExecutor` retains the existing PyAutoGUI/Unicode/keyboard implementation.
The old Gemini `ComputerUseSession` remains available for compatibility.

## Execution

The guarded path is observe → one model action → user review → validate foreground
handle/process → act → capture → model verification. Window titles are matched
against a user-supplied allowlist; the action must also name the exact observed
title. Title matching is a permission aid, not an OS security boundary. Unknown
dialogs and focus changes block the run. Three unchanged observations block it.
This heuristic can stop valid invisible operations; it is not semantic verification.

Time, action, token and context-turn limits bound a session. Token limits stop the
next request after reported usage reaches the threshold; they are not a prepaid
hard dollar cap. Calls can finish after a time limit while their results are
discarded. Retries are capped at three attempts for rate-limit/server errors.
Cancellation prevents subsequent actions; synchronous SDK calls return on timeout.
Pause releases held inputs. Resume sends a not-executed result and a fresh image,
so a pre-pause action is never replayed blindly. Resume after process exit is absent.

Provider text without actions is blocked/partial unless an explicitly supplied
external outcome verifier confirms the goal. CLI/UI do not currently install such
a verifier. Users review files and application state using ACCEPTANCE.md.

## Privacy

The guarded engine keeps screenshots and voice WAV buffers in memory. Primary
desktop screenshots can include other visible windows; window allowlisting does
not crop or redact the desktop. Close private content before starting. Dry-run
still sends the screenshot to the selected provider. There is no fallback or
broadcast to another provider. OpenAI/Gemini session continuity uses provider-side
state and therefore follows the provider's retention policies; in-memory local
capture is not a zero-retention API guarantee.

Environment variables take precedence over optional Windows Credential Manager.
`credentials.save_key()` requires a Windows keyring backend. No API keys are written
to project files by the app. The legacy logger no longer logs instructions/model
responses. CLI action review displays text intentionally; do not redirect that
interactive output into public logs. Screenshots, audio and prompts are not part
of the committed test evidence.

The microphone opens only after Record is clicked; max duration is 30 seconds.
Transcripts are reviewed before starting tasks. Audio goes to OpenAI even when
another provider is selected for reasoning; the button discloses that choice.

## Limitations and threat model

Screen content is explicitly untrusted in the system prompt. This is defense in
depth, not a solved prompt-injection classifier. Physical actions require user
review because clicks and shortcuts can perform sensitive operations whose
meaning cannot reliably be inferred from a coordinate alone. There is no shell
tool. Users must reject credential, purchase, account-change, security-dialog,
delete and overwrite operations unless handling the appropriate action themselves.
Foreground checks reduce misdirected input; Windows focus can still race between
a check and OS input delivery. Do not use this for security-sensitive automation.

Only the primary monitor is supported. Screen normalization preserves the existing
logical-size mapping; mixed-DPI/multi-monitor operation is not validated. PyAutoGUI
movements remain bounded synchronous calls, so stop latency is not instantaneous.
Held keys/buttons are released on stop/errors; a fallback private PyAutoGUI backend
release is used when the corner failsafe prevents normal release.

## Optional interface

Qt Widgets (PySide6 Essentials) provides the control center without WebEngine.
Worker threads keep network calls off the GUI thread. The window minimizes during
operation; approval dialogs restore it and allow five seconds to return focus.
This is a control-center implementation, not the complete requested premium UI.
Speech transcription and synthesis use official OpenAI Audio endpoints; recording
device selection is available programmatically. Streaming/VAD/realtime, automatic
spoken progress and Gemini Live are not implemented.

## API references checked on 2026-12-13

- [OpenAI Responses function calling](https://developers.openai.com/api/docs/guides/function-calling)
- [Claude client tools](https://platform.claude.com/docs/en/agents-and-tools/tool-use/implement-tool-use)
- [Gemini Interactions](https://aistudio.google.com/docs/interactions-overview)
- [Gemini function calling](https://aistudio.google.com/docs/function-calling)
- [Gemini computer use](https://aistudio.google.com/docs/computer-use)
- [OpenAI transcription](https://developers.openai.com/api/docs/guides/speech-to-text)
- [OpenAI speech synthesis](https://developers.openai.com/api/docs/guides/text-to-speech)

Native computer-tool schemas differ from custom tools. The new adapters deliberately
advertise custom-tool capabilities only. SDK contract tests are not live API validation.
