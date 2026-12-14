# Security and privacy

Opening the UI does not capture the microphone or desktop. Starting a task sends its prompt/observations to the configured authorized provider route; dry-run still sends data. Realtime voice visibly streams microphone audio during its explicit command. Image utilities upload only the specified prompt/source image.

Keys belong in environment variables, ignored .env or Windows Credential Manager. History is off by default and encrypted with Windows DPAPI when enabled. This protects files at rest, not a compromised logged-in account. Optional screenshots and asset/provenance files are local plaintext. Do not put credentials in prompts or metadata.

The engine rejects unknown actions, invalid coordinates, unsupported batches and mismatched foreground/process targets. All physical actions are reviewed, including shortcuts/text. Detected password controls block typing; unknown surfaces still need judgment. Screenshots/tool results are untrusted evidence, not permission. No shell, arbitrary generated scripts or unrestricted UXP evaluation is exposed.

Pause/Stop release input; text and segmented drag recheck focus. Esc and corner failsafes remain. Network calls can finish after Stop but must not trigger further input. Crashes leave uncertain action outcomes: resume observes first and retains attempt counts. Durable reservations prevent uncertain requests from restoring spending allowance.

Providers and fallback require explicit configuration. No background screenshot broadcast occurs. Local spending estimates are not remote billing guarantees; voice/image utilities are separate. Use provider-side limits as well.

Output inspection verifies bytes/metadata, not creative quality. Reopen Photoshop files to inspect actual editable layers. Avoid sensitive windows on every captured monitor. Authentication, protected desktops and elevation prompts require manual handling.
