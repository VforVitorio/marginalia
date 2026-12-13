# Tasks

## 1. Persist the provider selection

- [x] 1.1 Add nullable provider, model, and account registration fields to job records and responses; verify v1.3 job JSON loads unchanged.
- [x] 1.2 Send the visible provider/model/account with imports; verify cross-tab changes, missing or corrupt settings, and invalid selections cannot silently redirect OCR.

## 2. Resolve engines from job records

- [x] 2.1 Build reconnects and resumes from the job binding; verify changing global provider or account settings does not change an existing job's engine.
- [x] 2.2 Reject missing saved providers and accounts without falling back; verify the job remains incomplete, page text is unchanged, and whitespace-only model selections return HTTP 422 without changing settings.
- [x] 2.3 Reconnect to an already-running job without rebuilding an engine from current settings; verify subscribers receive the existing runner's stream.

## 3. Bind legacy jobs explicitly

- [x] 3.1 Require the client-observed binding for resume and allow a deliberate rebind while idle; verify stale requests and requests during OCR return a conflict.
- [x] 3.2 Refresh Review after a resume conflict and disable Continue for account providers without a selected account; verify completed legacy jobs still export.
- [x] 3.3 Verify binding an old job preserves completed pages, edited text, and partial export contents.

## 4. Integrate and document

- [x] 4.1 Update architecture/API documentation and verify the cross-tab PDF import, reload, resume, provider switch, Review, and Markdown export path in desktop and mobile Chromium.
- [x] 4.2 Run backend and frontend required checks and strict OpenSpec validation.
