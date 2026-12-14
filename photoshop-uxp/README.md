# Optional hybrid precision panel

This is a separate, visible UXP mode for Photoshop 24.2+. Install/load manifest.json with Adobe UXP Developer Tool, then open the P-Pointer panel. Live Photoshop execution has not been verified here.

1. Validate/export: `python -m src.utilities precision-plan examples/precision-plan.json .app-data/review-plan.json` (create the destination directory first).
2. Load the plan in the panel and inspect it fully.
3. Apply explicitly. A loaded plan is consumed once; failures may have partially changed the document. Inspect it before loading another plan.
4. Export structural evidence with the file picker. Save PSD/PNG through Photoshop's UI and reopen them for acceptance checks.

Operations: create RGB document, create group, create editable text, rename layer, set opacity, translate layer. Existing-document plans require its exact document_id; layer operations require layer_id. The active document is checked before mutation. Groups/text are not automatically nested or artistically styled. Other design operations remain in the physical workflow.

No eval, arbitrary batchPlay, network bridge or unrestricted paths are accepted. File access uses the UXP picker. Node tests verify validation and injected modal dispatch, not Adobe runtime compatibility.
