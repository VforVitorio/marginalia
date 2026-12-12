# Tasks

## 1. Synchronize and stop OCR

- [x] 1.1 Send a page snapshot before live changes and reconcile it in Review.
- [x] 1.2 Cancel the runner on Stop and persist its stopped status and incomplete prefix.
- [x] 1.3 Keep the job stopped across reloads and resume from the first incomplete page after an explicit request.
- [x] 1.4 Keep queued pages read-only while OCR runs or is disconnected, and unlock incomplete pages after Stop or provider error.
- [x] 1.5 Restore the current job after a browser reload and offer recovery if the API cannot load it.
- [x] 1.6 Preserve failed jobs and their saved corrections across reloads until the user explicitly retries.
- [x] 1.7 Reject edits to incomplete pages atomically while OCR is pending or running.
- [x] 1.8 Compare the completion flag and expected text for every manual edit under the store lock.
- [x] 1.9 Keep the persisted comparison base separate from the OCR prefix and explain what restarting replaces.

## 2. Wait for saved edits before export

- [x] 2.1 Serialize saves for each page and keep Export unavailable until all current edits are saved.
- [x] 2.2 Offer partial export explicitly after a confirmed Stop with saved transcription.
- [x] 2.3 Enforce job export eligibility at the API and cover running rejection and stopped-prefix export.
- [x] 2.4 Apply Review's export readiness to the step indicator and the page action.
- [x] 2.5 Prevent Review from unmounting through in-app navigation while saves or Stop and Resume requests are pending.

## 3. Verify

- [x] 3.1 Add regression coverage for reconnect, stopping, and resuming, and verify heartbeat ordering without requiring the first frame to carry data.
- [x] 3.2 Run the regression tests and exercise import, Stop, edit, and export through Vite and FastAPI.
- [x] 3.3 Delay a save, attempt both navigation paths, return a failed PUT, and verify export contains the value acknowledged on retry.
- [x] 3.4 Verify stale-tab editing and reload of a corrected failed job through the API and browser.
- [x] 3.5 Hold an incomplete page edit until OCR completes and verify the API rejects it and exports the OCR text.
- [x] 3.6 Verify a stale completed-page edit cannot overwrite a correction acknowledged in another tab.
- [x] 3.7 Verify that concurrent edits to stopped pages preserve the first saved correction and that provider error uses the stored base.

Issue #203 supplies store mutation safety. Verify concurrent job writes with that change in place.
