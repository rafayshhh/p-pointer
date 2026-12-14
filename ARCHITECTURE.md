# Architecture

CLI and Qt share Runtime: Settings → Router + SpendLedger → Workflow → TaskEngine → ActionExecutor.

- providers.py handles official SDKs, public-text streaming, final-response parsing, retries and usage. native.py normalizes provider tools and safety acknowledgements into strict DesktopAction objects.
- routing.py selects explicitly authorized profiles. Planner/creative reports use text; executor/perception/evaluation may receive screenshots. Fallback starts a fresh session without replaying pending input.
- workflow.py maintains milestones and bounded observed records, rotates context, accepts revisions and performs limited visual critique. Visual critique cannot certify editable layers.
- task_engine.py observes, checks scope/freshness/ownership, asks for physical approval, checkpoints the pending attempt, executes one action and observes again. Completion requires external verification. Cumulative budgets and uncertain attempts survive resume.
- screen.py / geometry.py provide DPI-aware virtual desktop mapping, resized screenshots, region detail and unchanged-screen detection. Native protocols still receive full-display observations; hashes do not imply provider-side image caching.
- accessibility.py reads focused control metadata/password status and supports exact-name grounding. Unavailable UIA falls back to reviewed visual input. Input guards recheck focus during text and segmented drag.
- persistence.py encrypts opt-in state with user-scoped Windows DPAPI. Ledger changes are persisted before requests when history is enabled; interrupted reservations count as spent on resume.
- voice.py handles bounded in-memory capture, energy VAD, transcription, speech and playback interruption. realtime_voice.py uses cancellable asyncio transports. utilities.py exposes bounded explicit streaming without desktop tools.
- assets.py validates image sizes, strips metadata and records provenance. hybrid.py exports allowlisted plans to the separate UXP panel, which checks active document/layer IDs within executeAsModal.

Qt workers keep API/audio work off the GUI thread. Cancellation suppresses subsequent input; nonstreaming requests may finish only at timeout. The original Gemini session and legacy diagnostics remain; default entry points use Runtime.

Native contracts implemented: OpenAI computer; Claude computer_toolset_20260801 with toolset_name=computer; Gemini Interactions computer_use desktop. Compatibility must be verified with the user's model/account.

References checked during implementation: [OpenAI computer tools](https://developers.openai.com/api/docs/guides/tools-computer-use.md), [Claude computer use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool), [Google computer use](https://ai.google.dev/gemini-api/docs/computer-use), [OpenAI realtime](https://developers.openai.com/api/docs/guides/realtime-transcription.md), [Gemini Live](https://ai.google.dev/gemini-api/docs/live), [Adobe document options](https://developer.adobe.com/photoshop/uxp/2022/ps-reference/objects/createoptions/documentcreateoptions).
