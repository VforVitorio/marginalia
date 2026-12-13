# Design

## Context

`JobRecord` currently stores pages, status, and source path. `POST /jobs` creates it before the Review step requests OCR, while `GET /jobs/{id}/stream` builds the engine from current settings. The in-process runner holds the first engine for its lifetime, but a reload or retry creates a new runner. Jobs from older releases have no provider metadata.

## Goals / Non-Goals

**Goals:**

- Persist the effective provider/model/account when a job is created.
- Rebuild OCR for reconnects and retries from the job record.
- Prevent automatic provider fallback if the job's saved selection is unavailable.
- Give legacy unfinished jobs a safe explicit binding path without losing their page work.
- Keep completed legacy jobs reviewable and exportable without an OCR provider.

**Non-Goals:**

- Store API keys or OAuth tokens in job metadata.
- Change local OCR, page save, stream, or export semantics.
- Add database or multi-process runner infrastructure.

## Decisions

1. Add nullable `provider_id`, `model`, and `account_id` fields to `JobRecord`. Old JSON records load with `None`; `JobOut` exposes only these non-secret identifiers and a resolved display label where available.
2. The provider status response includes the active provider and account from the same settings snapshot as the model shown in the header. At `POST /jobs`, the importing tab sends that selection as multipart `provider_id`, `model`, and optional `account_id` fields. The server validates the submitted values without reading the current global selection. A provider with an incomplete or invalid selection returns an actionable error. An import without a visible selection creates a paused job with no binding. Provider status exposes whether settings could be read so the tab can distinguish unreadable settings from a missing file.
3. Build the OCR engine from the saved job fields when a new runner is needed. A settings change does not affect a bound job. An active runner remains the source of truth when another tab reconnects, and completed jobs can load/export without reconstructing an engine.
4. Require the binding visible in Review as the JSON `expected_binding` field on resume, including `null` for an unbound job. An optional `selection` object rebinds a stopped or failed job. Compare the expected binding before validating providers and compare again under the job mutation lock before changing the status. A mismatch returns HTTP 409. Review reloads the job after a conflict and asks for a fresh action. An active runner blocks rebinding.
5. Normalize an old job with unfinished pages and no binding to stopped when opening Review. Streaming that job does not start OCR. Review offers a deliberate Continue action with the selected provider and model. When the provider requires an account, Review disables Continue until one is selected. Completed legacy jobs do not require a binding.
6. Keep the runner tied to the engine it started with. When that runner is still active, a reconnect subscribes to it without rebuilding from settings. When no runner exists, the provider registry resolves the saved provider exactly and fails if it is missing.

## Risks / Trade-offs

- The original provider cannot be reconstructed for unfinished jobs created before this change. Those jobs pause until the user chooses a provider; completed pages and partial exports remain available.
- A provider can be removed or an account disconnected after job creation. The job remains intact and can resume after restoration or an explicit rebind.
- A new installation first needs a provider and model selected in the header. Uploading first keeps the job ready for a deliberate selection in Review.

## Migration Plan

1. Add nullable binding fields and verify old `job.json` records still load.
2. Capture the provider/model/account displayed by the importing tab on new job creation.
3. Construct engines from saved bindings and prevent fallback for missing selections.
4. Add explicit binding through resume and show the action in Review.
5. Verify provider changes, reconnects, resumes, and completed legacy exports through the running app.
