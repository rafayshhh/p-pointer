![P-Pointer](assets/p-pointer%20logo.png)

# P-Pointer

A supervised Windows desktop operator with a provider-independent execution engine.
This is an incremental P-Pointer 2.0 foundation, **not a verified autonomous
Photoshop designer**. The MIT license, branding, history and Gemini integration remain.

## Implemented

- Official OpenAI Responses, Anthropic Messages and Google Interactions adapters
  using a common, strictly validated custom vision tool.
- Existing PyAutoGUI clicks, shortcuts, Unicode/multiline typing, drag and scrolling,
  plus drawing paths and held-input cleanup.
- Foreground handle/process checks, permitted-window titles, one action per
  observation, post-action capture and unchanged-screen detection.
- Dry-run, Esc stop, corner failsafe, action/time/token/context budgets, bounded
  provider retries, pause/replan/resume and human takeover.
- In-memory screenshots, adaptive image size, token accounting, sanitized errors
  and optional Windows Credential Manager storage.
- Physical Photoshop workflow/creative-brief guidance with visual critique prompts.
- Optional PySide6 control center, explicit voice recording and OpenAI transcription.
  Speech synthesis is available programmatically.

## Windows setup

Python 3.10+ and an unlocked interactive Windows desktop are required. The development
environment uses Python 3.15. Keep the target application on the primary monitor.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
# Optional Qt, recording and credential vault:
.\venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
Copy-Item .env.example .env
```

`requirements-windows.txt` records the exact verified development environment.
Use it when reproducing that Windows/Python environment. The smaller optional UI
requirements use PySide6 Essentials and do not require Qt WebEngine.

Configure only the providers you intend to use. Never commit `.env`.

| Provider | Credential | Model setting | New engine mode |
|---|---|---|---|
| Gemini | `GEMINI_API_KEY` | `GEMINI_MODEL`; CLI default `gemini-4-hydrogen` | Custom vision tool, Interactions |
| Claude | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL`, required | Custom vision tool, Messages |
| OpenAI | `OPENAI_API_KEY` | `OPENAI_MODEL`, required | Custom vision tool, Responses |

Choose an image-input/function-calling model available in your account.
`Session.models()` lists account models but does not certify capabilities.
Native Gemini computer use remains in `src.agent.ComputerUseSession` and the original
diagnostics. Native Claude/OpenAI computer tools are not implemented. There is no
automatic fallback or screenshot broadcast to another provider.

`src.credentials.save_key(provider, key)` stores keys through Windows Credential
Manager from trusted setup code. Environment variables take precedence. The UI
does not yet have an API-key editor.

## Usage

Open the target manually first. Starting a task authorizes screenshot upload to
the selected provider, including in dry-run. Close private desktop content. Restore
the permitted target during the five-second countdown.

```powershell
.\venv\Scripts\python.exe main.py "Select the text tool" --provider gemini --allow-window Photoshop --photoshop
.\venv\Scripts\python.exe main.py "Type a greeting in this new document" --provider claude --allow-window Notepad --live
.\venv\Scripts\python.exe main.py "Review the canvas and improve spacing" --provider openai --allow-window Photoshop --photoshop --live --max-steps 100
.\venv\Scripts\python.exe main.py --gui
```

Dry-run validates one action without input. Live mode requires approval of **every**
action. Review typed text, coordinates and shortcuts; restore the target within five
seconds after approving. Focus changes block input. The guarded engine rejects
`--auto-approve` and `--save-screenshots`. Legacy `--thinking-level` and `--delay`
apply only to the preserved Python legacy loop, not the new guarded path.

Defaults: 100 actions, 900 seconds, 100,000 reported tokens and 40 provider turns.
Use `--max-seconds` and `--max-tokens` to adjust budgets. These are not hard dollar
limits. No-action responses are blocked/partial unless an external outcome verifier
confirms success. CLI/UI do not install one; inspect actual results independently.

## Voice

Install optional dependencies, enable Windows microphone permissions and configure
OpenAI. Click **Record voice command (OpenAI)** to activate; click again to stop,
or wait for the 30-second cap. Audio goes to OpenAI after stop even when another
provider handles reasoning. Review the transcript before starting a task.

Exact pause/resume/stop phrases control tasks; other transcripts populate the input.
Urdu stop phrases are recognized; live language accuracy remains untested.
`Recorder(device=...)` supports device selection programmatically.
`Speech.synthesize(text)` returns AI-generated WAV speech; playback and spoken
progress are not wired into the UI. No microphone opens at import/startup.

## Tests and documentation

```powershell
.\venv\Scripts\python.exe -m unittest discover tests -v
.\venv\Scripts\python.exe -m compileall -q src main.py
```

Offline tests use fake screenshots and mocked SDK/input calls; they do not prove
physical operation. Original `test_step2.py`, `test_step3.py` and `test_step4.py`
diagnostics remain available and may capture/store screenshots. The last can
operate the desktop with `--interactive`.

See [architecture/security](ARCHITECTURE.md), [live acceptance](ACCEPTANCE.md), and
[implementation checklist](IMPLEMENTATION.md) for evidence and remaining work.

## Known limitations

- Photoshop output, editable posters and product advertisements are not live-verified.
- Automatic role routing, native Claude/OpenAI tools, streaming, persisted recovery,
  context summarization and hard monetary reservation are not implemented.
- Primary monitor only; mixed-DPI/multi-monitor operation remains unverified.
- No UI Automation, launch/focus manager, Adobe UXP/hybrid mode or image assets API.
- No VAD, realtime/Gemini Live, streaming voice or full spoken conversation.
- UI lacks persistent history, file links, screenshot preview, cost display,
  model discovery/settings editor and floating panel.
- Prompt instructions and human review do not guarantee prompt-injection safety.
  Foreground checks cannot eliminate the OS input race entirely.
- Synchronous SDK calls run off the GUI thread. Cancellation prevents subsequent
  input, but an in-flight request can take until timeout to return.

For startup failures check keys/model and dependencies. For capture errors unlock
the desktop. For focus blocks restore the permitted window and restart. Clipboard
failures stop Unicode typing instead of dropping characters. Inspect unexpected
dialogs manually. Do not automate credential entry or security prompts.

Experimental; unaffiliated with Adobe, OpenAI, Anthropic or Google. Photoshop and
provider names are their respective owners' trademarks. [MIT License](LICENSE).
