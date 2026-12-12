# Design

## Stream state

The runner keeps the current page index and the chunks generated for that page. A new subscriber receives one snapshot of saved pages with the active page overlaid. The runner captures the snapshot and registers the subscriber in the same event-loop turn, so a chunk belongs either to the snapshot or to the live stream. Review replaces text when applying a snapshot and retains edits made in that Review session.

The SSE transport can send keep-alive comments whenever no data frame is ready, including before the initial snapshot. Data frames remain in the order the runner emits them.

## Browser reload

The browser stores the active job's ID, name, and page count. A reload opens Review, which fetches the job and transcript from the API before opening a stream. Review offers Retry load and Back to Import if the API cannot load the job. The reference stays available until the user forgets the job, finishes the workflow, or imports another notebook. Transcript and credential storage stays on the server.

## Stop and Resume

`POST /api/jobs/{job_id}/stop` cancels the shared background runner and waits for it to finish. The runner saves the generated prefix with the page still incomplete before it publishes the stopped event. Closing a stream only removes its subscriber.

The job persists the `stopped` status. Reloading Review restores the saved text and the Resume action. A stream requested while stopped returns the saved snapshot and closes. `POST /api/jobs/{job_id}/resume` changes the job to `pending`, which allows a new stream to start the runner. The runner skips completed pages. When it starts the unfinished page, the new transcription replaces the old prefix.

Review keeps unfinished pages read-only while OCR runs or the connection is lost. Completed pages remain editable. After Stop, the user can edit and save the persisted prefix. A provider error unlocks the editor and retains the visible text for review or retry. The error status survives reload and a new stream can only restart OCR after the explicit Resume API request.

Review sends the saved text and completion flag that the edit started from, including on retries. It takes this base from persisted page snapshots, the completion event, or the last acknowledged save. If OCR fails, the terminal event refreshes the saved base and Review keeps displaying the last OCR prefix. The edit API checks both expectations under the same lock as the write. Repeating a save succeeds if the text is already saved and the completion flag still matches. The API also rejects edits to incomplete pages while the job is pending or running. Issue #203 supplies the shared lock and atomic-write safeguards.

Review disables Resume and Retry OCR while there is an unacknowledged edit. It explains that a deliberate restart replaces unfinished text. A rejected edit remains visible so the user can recover it.

## Export

Review offers full export after OCR completes and all edits are saved. After confirmed Stop, it offers partial export if a completed page or saved OCR text exists. Partial export uses the normal note format in source page order. It includes the saved prefix and leaves sections for unstarted pages blank. The Export button and the step indicator use the same readiness state. A failed save keeps both entry points unavailable until the edit is saved.

App keeps Review mounted while a save is scheduled or in flight or a Stop or Resume request is pending. It disables Back and step navigation and rechecks the pending state before any animated transition completes. A browser unload during pending work prompts the user before leaving.

The export API accepts completed jobs and stopped jobs with saved transcription. It returns HTTP 409 for other lifecycle states or when a stopped job has no saved transcription.
