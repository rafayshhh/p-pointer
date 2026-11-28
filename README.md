![P-Pointer](assets/p-pointer%20logo.png)

# P-Pointer

An autonomous Windows desktop agent powered by the **Google Gemini Interactions API (Computer Use)** to interact with creative software and desktop workflows with layered safety guardrails.

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![AI Model](https://img.shields.io/badge/Model-Gemini%204%20Hydrogen-orange.svg)](https://aistudio.google.com/docs/computer-use)
[![Automation](https://img.shields.io/badge/Engine-PyAutoGUI-green.svg)](https://pyautogui.readthedocs.io/)

---

## Overview

**P-Pointer** enables Gemini Computer Use (`ENVIRONMENT_DESKTOP`) to observe your Windows desktop via screenshots, reason through multi-turn UI steps (`client.interactions.create` + `previous_interaction_id`), and safely execute mouse, keyboard, drag, and scroll actions via PyAutoGUI.

Originally designed to automate creative tools such as Adobe Photoshop, P-Pointer enforces strict human-in-the-loop safety guardrails, handles Gemini-to-PyAutoGUI key translation, supports Unicode typing, and keeps Windows desktop coordinate mapping consistent.

---

## Key Safety Guardrails

P-Pointer enforces **5 mandatory layers of defense** before and during execution:

| Guardrail | Mechanism | Behavior |
| :--- | :--- | :--- |
| **1. Emergency Kill Switch** | Global `Esc` key listener (`pynput`) | Pressing `Esc` at any moment immediately aborts execution and halts the loop. |
| **2. Corner Failsafe** | `pyautogui.FAILSAFE = True` | Slamming the cursor into any screen corner raises `FailSafeException` and halts safely. Intentional corner clicks `(0, 0)` are offset inward by 1 px so the agent cannot self-trip. |
| **3. Dry-Run Default** | `dry_run=True` (`--live` to actuate) | Simulates coordinates, normalized keys, drag targets, and scroll ticks without moving the mouse or typing. |
| **4. Confirmation Prompt** | Interactive `y/n` + Gemini `safety_decision` | Prompts before live actuation (`--auto-approve` skips routine steps, but Gemini `safety_decision: require_confirmation` **always** forces user approval). |
| **5. Hard Step Limit** | `max_steps` cap (default `5` in CLI, `1` in executor) | Bounds total actions per run to prevent runaway automation loops. |

---

## Supported Action Catalog (`ENVIRONMENT_DESKTOP`)

`src/executor.py` translates Gemini Computer Use `function_call` steps (and legacy aliases) into native Windows actions:

- **Mouse Actions**:
  - `click` / `left_click` / `click_at` — Left-click at normalized `(x, y)`
  - `right_click` / `context_click` — Right-click context menu
  - `double_click` / `triple_click` / `middle_click` — Selection & canvas navigation
  - `mouse_down` / `mouse_up` — Hold and release left button (e.g., painting/drawing)
  - `move` / `hover` / `hover_at` / `cursor_position` — Move cursor without clicking
- **Drag & Drop**:
  - `drag_and_drop` / `drag` / `drag_to` — Supports `start_x`/`start_y` + `end_x`/`end_y`, `destination_x`/`destination_y`, and `to_x`/`to_y`
- **Keyboard Automation** *(with X11/Gemini key normalization)*:
  - `type` / `type_text_at` / `write` — Click optional target `(x, y)`, honor `clear_before_typing` and `press_enter`, with clipboard fallback (`pyperclip`) for Unicode text
  - `press_key` / `press` / `key_press` — Automatically translates Gemini tokens (`Return`, `Control`, `Escape`, `BackSpace`, `Page_Up`, `ArrowUp`, `Super_L`) into valid PyAutoGUI keys (`enter`, `ctrl`, `esc`, etc.)
  - `key_down` / `key_up` — Modifier holds (`Control`, `Shift`, `Alt`, `Space`)
  - `hotkey` / `keyboard_shortcut` / `key_combination` — Simultaneous chords (e.g., `["Control", "s"]` -> `ctrl+s`)
- **Viewport & Timing**:
  - `scroll` / `scroll_at` / `scroll_document` — Supports `direction` (`up`, `down`, `left`, `right`) + `magnitude_in_pixels` (vertical `scroll` and horizontal `hscroll`)
  - `take_screenshot` — Refresh screenshot state cleanly in multi-turn loops
  - `wait` — Deterministic pause (`seconds` / `duration`)

---

## Architecture

```
P-Pointer/
├── main.py                  # CLI entrypoint & multi-turn Observe -> Reason -> Act -> Observe loop
├── src/
│   ├── screen.py            # 64-bit Win32 desktop-attached capture, geometry & PNG/base64 helpers
│   ├── agent.py             # Gemini Interactions API ComputerUseSession (gemini-4-hydrogen)
│   └── executor.py          # Coordinate/bbox parsing, key normalization, action dispatch & 5 guardrails
├── tests/                   # Automated offline unit test suite (no API key required)
│   ├── test_screen.py       # Capture geometry and in-memory PNG/base64 tests
│   ├── test_executor.py     # Key mapping, scroll/drag, safety_decision & guardrail tests
│   ├── test_agent.py        # Key sanitization & mocked Interactions API multi-turn tests
│   └── test_main.py         # Closed-loop orchestrator dry-run and live-turn tests
├── test_step2.py            # Manual screen capture diagnostic
├── test_step3.py            # Single-turn Gemini Computer Use perception test
├── test_step4.py            # Guardrails & desktop action dry-run/interactive test
├── requirements.txt         # Core dependencies (google-genai>=3.5.0, pyperclip, etc.)
└── .env.example             # Environment template
```

---

## Installation & Setup

### 1. Prerequisites
- Windows 10 or 11 (64-bit)
- Python 3.10+
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/app/apikey)

### 2. Clone & Create Virtual Environment
```powershell
git clone https://github.com/rafayshhh/p-pointer.git
cd p-pointer

python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 4. Configure Environment
```powershell
Copy-Item .env.example .env
```
Edit `.env` and set your API key (`.env` is strictly git-ignored):
```env
GEMINI_API_KEY=AIzaSy...
# Optional overrides:
# GEMINI_MODEL=gemini-4-hydrogen
# GEMINI_THINKING_LEVEL=medium
```

---

## Usage

### Run the Autonomous Agent (`main.py`)
By default, `main.py` runs in **safe dry-run mode** (captures the screen, asks Gemini for the next action, and simulates without touching mouse or keyboard):
```powershell
.\venv\Scripts\python.exe main.py "Open the Windows Start menu"
```

Run live with interactive `y/n` approval per action:
```powershell
.\venv\Scripts\python.exe main.py "Open Notepad and type Hello World" --live --max-steps 5
```

Common CLI flags:
- `--live` — Enable physical mouse/keyboard execution
- `--auto-approve` — Skip routine per-step `y/n` prompts in live mode (`safety_decision` confirmations, `Esc`, corner failsafe, and `--max-steps` remain enforced)
- `--max-steps 8` — Cap maximum actions in the session (default `5`)
- `--model gemini-4-argon` — Override model for the run
- `--thinking-level high` — Set reasoning depth (`low`, `medium`, `high`, `xhigh`)
- `--save-screenshots` — Save turn screenshots into `screenshots/` (git-ignored)

---

## Verification & Testing

### Automated Offline Test Suite
Run all unit tests without an API key or moving the cursor:
```powershell
.\venv\Scripts\python.exe -m unittest discover tests -v
```

### Step-by-Step Manual Harnesses
```powershell
# Step 2: Screen capture & display dimensions
.\venv\Scripts\python.exe test_step2.py

# Step 3: Live Gemini Computer Use single-turn perception (requires .env)
.\venv\Scripts\python.exe test_step3.py

# Step 4: Desktop action simulation & step-limit checks (add --interactive for live click test)
.\venv\Scripts\python.exe test_step4.py
```

---

## Windows Display Scaling & Coordinates

Gemini Computer Use operates on a normalized `0–999` grid regardless of screen resolution. On Windows, importing `pyautogui` initializes system DPI awareness (`SetProcessDPIAware()`), and `src/screen.py` queries `pyautogui.size()` while attached to the active input desktop so captured image dimensions and PyAutoGUI coordinates stay aligned.

---

## Legal & Trademarks

- **Experimental & Unofficial**: P-Pointer is an experimental research project exploring autonomous desktop agents.
- **Adobe Trademark Notice**: Not affiliated with, endorsed by, or sponsored by Adobe Inc. *Photoshop* is a registered trademark of Adobe Inc.
- **Google Gemini**: Gemini and Google GenAI are trademarks of Google LLC.

---

## License

This project is licensed under the [MIT License](LICENSE).
