# Design

## Stream state

The runner keeps the current page index and the chunks generated for that page. A new subscriber receives one snapshot of saved pages with the active page overlaid. The runner captures the snapshot and registers the subscriber in the same event-loop turn, so a chunk belongs either to the snapshot or to the live stream. Review replaces text when applying a snapshot and retains edits made in that Review session.

The SSE transport can send keep-alive comments whenever no data frame is ready, including before the initial snapshot. Data frames remain in the order the runner emits them.

## Stop and Resume

`POST /api/jobs/{job_id}/stop` cancels the shared background runner and waits for it to finish. The runner saves the generated prefix with the page still incomplete before it publishes the stopped event. Closing a stream only removes its subscriber.

The job persists the `stopped` status. Reloading Review restores the saved text and the Resume action. A stream requested while stopped returns the saved snapshot and closes. `POST /api/jobs/{job_id}/resume` changes the job to `pending`, which allows a new stream to start the runner. The runner skips completed pages. When it starts the unfinished page, the new transcription replaces the old prefix.

Review makes a page read-only while it is streaming. After Stop, the user can edit and save the persisted prefix. A provider error unlocks the editor and retains the visible text for review or retry. Issue #203 supplies the shared lock and atomic-write safeguards for concurrent OCR and edit writes to the job record.

## Export

Review offers full export after OCR completes and all edits are saved. After confirmed Stop, it offers partial export if a completed page or saved OCR text exists. Partial export uses the normal note format in source page order. It includes the saved prefix and leaves sections for unstarted pages blank. The Export button and the step indicator use the same readiness state. A failed save keeps both entry points unavailable until the edit is saved.

The export API accepts completed jobs and stopped jobs with saved transcription. It returns HTTP 409 for other lifecycle states or when a stopped job has no saved transcription.
