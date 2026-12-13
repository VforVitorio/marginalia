# Tasks

## 1. Persist the provider selection

- [ ] 1.1 Add nullable provider, model, and account registration fields to job records and responses; verify v1.3 job JSON loads unchanged.
- [ ] 1.2 Snapshot the effective selected provider/model/account when creating a job; verify no-secret metadata is written before the first OCR request.

## 2. Resolve engines from job records

- [ ] 2.1 Build reconnects and resumes from the job binding; verify changing global provider or account settings does not change an existing job's engine.
- [ ] 2.2 Reject missing saved providers and accounts without falling back; verify the job remains incomplete and its page text is unchanged.
- [ ] 2.3 Reconnect to an already-running job without rebuilding an engine from current settings; verify subscribers receive the existing runner's stream.

## 3. Bind legacy jobs explicitly

- [ ] 3.1 Add an API to bind or explicitly rebind an unfinished job; verify it rejects running jobs and validates provider/model/account IDs.
- [ ] 3.2 Show Review a Continue with provider action for unbound legacy jobs; verify completed legacy jobs remain reviewable and exportable without a provider.
- [ ] 3.3 Verify binding an old job preserves completed pages, edited text, and partial export contents.

## 4. Integrate and document

- [ ] 4.1 Update architecture/API documentation and test the actual PDF import, reload, resume, provider switch, Review, and Markdown export path in Chromium.
- [ ] 4.2 Run backend and frontend required checks and strict OpenSpec validation.
