![P-Pointer](assets/p-pointer%20logo.png)

# P-Pointer 2.0

P-Pointer is a Windows desktop assistant for supervised tasks, including creative work in Photoshop. Choose a target window, review the proposed actions and verify the result from the Qt control center.

**Before your first run**, open a blank document with no sensitive information. Dry-run mode keeps physical input disabled but can still send screen observations to your selected provider. Review [security and data handling](SECURITY.md) before connecting an account.

## Windows installation

Use Python 3.11+ on an unlocked interactive desktop. The verified environment uses Python 3.15. No local GPU is required.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\venv\Scripts\python.exe main.py --gui
```

Choose the dependency set that matches your workflow. Run commands with the project virtual environment.

| File | Use |
| --- | --- |
| [requirements.txt](requirements.txt) | Command-line interface and provider engine |
| [requirements-desktop.txt](requirements-desktop.txt) | Desktop interface, audio, Credential Manager and UI Automation |
| [requirements-windows.txt](requirements-windows.txt) | Pinned Windows environment |

Store keys through Settings → credential vault, or environment variables / local .env. Settings JSON rejects API-key fields.

| Provider | Key | Model setting | Implemented tool modes |
|---|---|---|---|
| OpenAI | OPENAI_API_KEY | OPENAI_MODEL or explicit model ID | Responses custom vision tool; native computer |
| Claude | ANTHROPIC_API_KEY | ANTHROPIC_MODEL or explicit model ID | Messages custom vision tool; native computer toolset |
| Gemini | GEMINI_API_KEY | GEMINI_MODEL; CLI default gemini-4-hydrogen | Interactions custom vision tool; native computer use |

Choose an account-accessible model supporting the selected tool mode. Test / Models queries availability without a screenshot; listing does not certify vision/native-tool support. Provider contracts are tested offline; account/model compatibility requires live credentials. Native action batches are rejected.

## First dry run

1. Select a provider and use **Test / Models** to check access. Choose a model compatible with the selected tool mode.
2. Select the blank document window, leave physical control unchecked and request a short edit.
3. Review the screenshot and proposed target. Stop if the wrong window is visible. In dry-run mode the document should remain unchanged.

## Start and control tasks

Choose a visible window or launch an explicitly configured application. Enter a task and start with physical control unchecked. Restore the target during the five-second countdown. Dry-run still sends observations to the selected provider but never injects input.

```powershell
.\venv\Scripts\python.exe main.py --provider openai --model YOUR_MODEL --allow-window Notepad "Write two lines in this new document"
# Add --live for physical input; --native selects native tools.
.\venv\Scripts\python.exe main.py --config examples/settings.json "Revise the current design" --photoshop --live
```

The GUI supports pause, fresh-observation resume, Send revision, Stop / Take over, screenshot preview, milestones, usage, encrypted history, output inspection, asset import, microphone selection and spoken updates. Esc and the PyAutoGUI corner failsafe stop input. Stop discards active recordings. Compact controls hide if Windows capture exclusion fails.

Settings supports single, auto and custom routing. Roles are planner, executor, perception, creative and evaluation. Auto ranks configured capability/priority/cost/latency metadata; it does not benchmark models. Fallback requires allow_fallback plus authorized_providers. Only the selected role receives that request. See [example settings](examples/settings.json). With --config, JSON supplies task settings instead of individual CLI budget/provider flags.

Action/time/token/context limits are enforced. max_usd is a conservative local request-admission budget using configured prices or reservations, **not a provider billing-account cap**. Unknown billing consumes the reservation; actual charges can exceed estimates. Image and voice utilities are outside the task ledger.

persist_history / --history opts into Windows DPAPI-encrypted checkpoints. --resume ID --history or Task history resumes from a fresh observation, carries budgets and never blindly replays uncertain actions. Provider/window scope must match. --save-screenshots separately opts into plaintext local images. --all-monitors enables virtual-desktop capture with negative origins and DPI-aware mapping.

## Creative work and Photoshop

Enable Photoshop creative workflow for design direction, milestones, editable-layer guidance and bounded visual critique. Imported assets retain rights/provenance records and placement guidance keeps smart objects and typography separate. Output verification checks actual bytes, dimensions, hashes and optional text/time. PSD headers/screenshots cannot establish layer editability: inspect the reopened document.

```powershell
.\venv\Scripts\python.exe -m src.utilities generate-image --provider openai --model YOUR_IMAGE_MODEL --prompt "An original cinematic chess asset, no lettering"
# Optional --edit PATH uploads that source image.
```

Physical Photoshop operation is the default. The optional [UXP precision panel](photoshop-uxp/README.md) is a visibly separate, manually reviewed mode for six typed operations. It cannot execute arbitrary generated scripts.

## Voice

Capture starts only on Record voice command. Recordings stay in memory, are bounded to 30 seconds, and go to OpenAI after recording ends. Optional VAD stops after speech and trailing silence. Streaming text is shown; commands include stop, pause, resume, status, undo, save and export. Free-form English/Urdu task text remains reviewable before starting. Recognition quality is not verified without credentials and a microphone test.

Spoken updates are opt-in and labeled AI-generated. Select Windows speech for local TTS or OpenAI for generated speech. Recording interrupts playback. Realtime adapters have an explicit CLI:

```powershell
.\venv\Scripts\python.exe -m src.utilities realtime-voice --provider openai --seconds 10
.\venv\Scripts\python.exe -m src.utilities realtime-voice --provider gemini --model YOUR_LIVE_MODEL --seconds 10
```

These visibly activate the microphone, stream one bounded turn, print transcription, and never authorize desktop actions. Ctrl+C stops them. Gemini audio callbacks are available programmatically; the CLI presents text to avoid microphone feedback.

## Test and troubleshoot

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests/uxp.test.js
.\venv\Scripts\python.exe -m compileall -q src main.py
.\venv\Scripts\python.exe -m pip check
```

See [acceptance](ACCEPTANCE.md), [architecture](ARCHITECTURE.md), [security](SECURITY.md), [delivery](DELIVERY.md) and [phase status](IMPLEMENTATION.md). Mocks do not certify physical workflows or professional designs. Live API/Photoshop acceptance is blocked by prerequisites; the Notepad helper retry also failed. No successful poster/PSD is claimed.

For startup failures use the virtual environment and check model/key configuration. Restore the exact permitted application for focus failures. Check an unlocked desktop for black capture. Select a microphone and check Windows permissions manually for audio failures. DPAPI requires the original Windows account/machine. A stopped nonstreaming request may take until timeout to return, but cannot authorize subsequent input.
