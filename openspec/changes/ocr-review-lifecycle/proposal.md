# Proposal

## Why

When Review rejoins an OCR stream, it can append a completed page twice and miss text already generated for the active page. Stop currently closes the browser connection while the server keeps transcribing, and Export can open before an edit has reached disk.

## What Changes

- Send the current page state when a subscriber joins, then send only subsequent live changes.
- Have Stop cancel OCR and save the active page's text as incomplete. The job stays stopped across reloads until the user chooses Resume.
- Restore the active job in Review after a browser reload using its saved browser reference.
- Wait for successful saves before offering full or partial export. Label partial export with the action it performs.
- Reject export requests unless the job is done or explicitly stopped with saved transcription.

## Capabilities

### New Capabilities

- `ocr-review-lifecycle` covers reconnecting, stopping, resuming, and exporting after review.

### Modified Capabilities

None.

## Impact

The change affects the job runner, job status, the OCR stream, the Stop, Resume, and Export APIs, and Review. Markdown output uses the existing format.
