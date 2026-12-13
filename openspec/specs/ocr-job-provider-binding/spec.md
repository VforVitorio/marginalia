# ocr-job-provider-binding Specification

## Purpose

Keep each OCR job tied to the provider, model, and account selected for that job when it reconnects, resumes, or retries.

## Requirements

### Requirement: Bind a new job to its selected OCR provider

When an OCR job is created, the application SHALL save the provider and model displayed by the importing tab. For account-based providers, it SHALL save that tab's selected account registration ID. The binding SHALL NOT contain credentials or use a global default.

#### Scenario: Create a job with a selected provider

- **WHEN** a user imports a PDF while a provider and model are selected
- **THEN** the job records that provider and model
- **AND** records the account registration ID when the provider uses an account

#### Scenario: Change global provider settings after job creation

- **WHEN** the user changes provider, model, or account settings after creating a job
- **THEN** the existing job continues to use its saved provider, model, and account

#### Scenario: Another tab changes settings before an import

- **WHEN** one tab changes the selected provider and another tab imports a PDF while showing the earlier selection
- **THEN** the job records the provider, model, and account shown in the importing tab

#### Scenario: Import without a visible OCR selection

- **WHEN** the importing tab has no visible provider and model
- **THEN** the app stores the PDF as an unbound job and keeps OCR idle
- **AND** unreadable settings do not supply a default provider

#### Scenario: Import with an invalid selection

- **WHEN** the request specifies a provider but the model is blank or the submitted selection is invalid
- **THEN** the API returns an actionable client error and does not start OCR

#### Scenario: Select a model containing only whitespace

- **WHEN** the user submits a provider selection whose model is empty after trimming
- **THEN** the API returns HTTP 422 and does not change the saved provider selection

### Requirement: Resume an OCR job with its saved binding

The application SHALL build reconnects, retries, and resumed OCR runs using the job's saved provider, model, and account registration. If any saved part is unavailable, the application SHALL keep unfinished pages incomplete and SHALL NOT fall back to another provider or account.

#### Scenario: Reconnect to a job after changing accounts

- **WHEN** the user reconnects to an unfinished job after selecting a different ChatGPT account
- **THEN** the job continues to use the account registration saved with the job

#### Scenario: A bound provider is unavailable

- **WHEN** the saved provider, model, or account cannot be restored
- **THEN** OCR does not start and the job remains resumable
- **AND** the interface explains that the saved selection must be restored or explicitly changed

#### Scenario: Resume with a stale binding

- **WHEN** Review submits a resume request using the binding it displayed before another tab rebound the job
- **THEN** the API returns HTTP 409 without changing the saved selection or starting OCR
- **AND** Review refreshes and shows the latest binding before another action

### Requirement: Require an explicit provider choice for legacy jobs

An older job without a saved provider binding SHALL NOT automatically resume unfinished pages with the current global provider. The application SHALL require an explicit provider and model choice before resuming OCR, while preserving saved page text, edits, and completed pages.

#### Scenario: Reopen a legacy job with unfinished pages

- **WHEN** the user opens a job created before provider binding was stored
- **THEN** unfinished OCR remains idle
- **AND** the interface asks the user to choose a provider and model before continuing

#### Scenario: Explicitly bind a legacy job

- **WHEN** the user confirms a provider and model for a legacy job
- **THEN** the application saves that binding before OCR starts
- **AND** preserves the job's completed pages and saved edits

#### Scenario: An account-based provider has no selected account

- **WHEN** Review shows a replacement provider that requires an account and none is selected
- **THEN** its Continue action stays disabled and the interface asks the user to select an account

#### Scenario: Export a fully completed legacy job

- **WHEN** a legacy job has no unfinished pages
- **THEN** the user can review and export its saved transcription without choosing a provider
