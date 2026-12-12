# Tasks

## 1. Synchronize and stop OCR

- [x] 1.1 Send a page snapshot before live changes and reconcile it in Review.
- [x] 1.2 Cancel the runner on Stop and persist its stopped status and incomplete prefix.
- [x] 1.3 Keep the job stopped across reloads and resume from the first incomplete page after an explicit request.
- [x] 1.4 Unlock the editor after Stop or provider error and preserve the available transcript.

## 2. Wait for saved edits before export

- [x] 2.1 Serialize saves for each page and keep Export unavailable until all current edits are saved.
- [x] 2.2 Offer partial export explicitly after a confirmed Stop with saved transcription.
- [x] 2.3 Enforce job export eligibility at the API and cover running rejection and stopped-prefix export.
- [x] 2.4 Apply Review's export readiness to the step indicator and the page action.

## 3. Verify

- [x] 3.1 Add regression coverage for reconnect, stopping, and resuming, and verify heartbeat ordering without requiring the first frame to carry data.
- [ ] 3.2 Run the regression tests and exercise the browser workflow through export.

Issue #203 supplies store mutation safety. Verify concurrent job writes with that change in place.
