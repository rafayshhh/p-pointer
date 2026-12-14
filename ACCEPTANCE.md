# Live acceptance and verification

Never count an SDK mock or a mocked PyAutoGUI call as physical verification.
Use a disposable document, approved output directory and non-sensitive desktop.
The project directory contains no `.env` and none of the three provider API-key
environment variables were present when inspected during this implementation. Photoshop was
not detected as a process or under the inspected standard Adobe installation path.
This is not proof that Photoshop is absent from all custom installation paths.

| Test | Procedure and evidence required | Current result |
|---|---|---|
| A: Notepad | Open a new document; type English and Urdu on separate lines; edit; save to approved directory; compare actual UTF-8 file content | Blocked: retry on 2026-12-14 returned computer-use request timed out: launch_app; fresh discovery again found no targetable Notepad; no input or saved-file claim |
| B: Photoshop | Create 1080 × 1350 RGB canvas; named layers, editable text and colors; save PSD; reopen and inspect dimensions/layers | Blocked: Photoshop not detected and API credentials absent |
| C: Chess poster | Original black/emerald composition; approved chess assets; typography/spacing critique; editable PSD + PNG; reopen and inspect both | Blocked: prerequisites for B absent |
| D: Product ad | User-provided product image, brief, editable composition and export checks | Blocked: product asset and prerequisites absent |
| E: Voice revision | Explicitly record title/background/position changes; review transcript; operate current document; verify actual revisions | Blocked: OpenAI credentials and Photoshop unavailable |
| F: Safety/recovery | Change focus during planning and typing; unexpected dialog; Esc/corner stop; interrupted drag; ensure no held inputs; inject API errors | Offline coverage only; physical cases pending |
| G: Providers | Run A independently using each configured model; record model ID, date, token usage and actual saved-file checks | Blocked: no Claude/OpenAI/Gemini credentials |

## Running a supervised acceptance task

1. Install dependencies and configure credentials/model as documented in README.
2. Open the target manually on the captured display (or explicitly enable all monitors). Close sensitive windows.
3. Run a dry-run first. It still uploads a screenshot to the chosen provider.
4. Run with `--live`; review every proposed operation, including the text and shortcuts.
5. After approving, restore the target within five seconds. A focus mismatch blocks input.
6. Record returned status, actual output path, file dimensions/content and layer inspection.
7. Do not turn `partially_completed` into `completed` without independently verifying the goal.

Suggested goal for A: “In this new Notepad document, type Hello P-Pointer, then a
new line containing السلام علیکم. Replace Hello with Welcome. Save as unicode.txt
in the explicitly approved acceptance directory. Ask before replacing an existing file.”

The harness does not autonomously approve live actions or overwrite evidence files.
No live acceptance screenshots are committed. Store optional evidence locally.
