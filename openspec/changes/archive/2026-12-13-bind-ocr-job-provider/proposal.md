# Proposal

## Why

Marginalia currently resolves the active OCR provider when a job stream opens, while the saved job record contains no provider or account binding. A reload, resume, or settings change can therefore send unfinished pages to a different provider or ChatGPT account than the one the user selected initially.

## What Changes

- Save the provider, model, and account registration ID displayed in the tab that imports the PDF.
- Keep imports without a provider selection paused.
- Build reconnects and retries from the job's saved selection rather than global settings.
- Reject stale resume requests after another tab changes the job's selection.
- Stop automatically resuming legacy jobs with unfinished pages when their original provider is unknown; require an explicit provider choice while preserving their saved pages and edits.
- Fail clearly when a saved provider or account is unavailable instead of choosing the first configured provider.

## Capabilities

### New Capabilities

- `ocr-job-provider-binding`: Bind an OCR job and its resumed pages to an explicit provider, model, and account registration.

### Modified Capabilities

None.

## Impact

Changes affect the on-disk job record, job creation and resume APIs, OCR engine construction, Review UI, and job migration behavior. This is required before ChatGPT plan OCR so a resumed job cannot silently change billing accounts.
