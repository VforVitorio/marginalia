# Spec Delta

## Purpose

Keep each OCR job tied to the provider, model, and account selected for that job when it reconnects, resumes, or retries.

## ADDED Requirements

### Requirement: Bind a new job to its selected OCR provider

When an OCR job is created, the application SHALL save the selected provider and model with the job. For account-based providers, it SHALL also save the selected account registration ID. The binding SHALL NOT contain credentials.

#### Scenario: Create a job with a selected provider

- **WHEN** a user imports a PDF while a provider and model are selected
- **THEN** the job records that provider and model
- **AND** records the account registration ID when the provider uses an account

#### Scenario: Change global provider settings after job creation

- **WHEN** the user changes provider, model, or account settings after creating a job
- **THEN** the existing job continues to use its saved provider, model, and account

### Requirement: Resume an OCR job with its saved binding

The application SHALL build reconnects, retries, and resumed OCR runs using the job's saved provider, model, and account registration. If any saved part is unavailable, the application SHALL keep unfinished pages incomplete and SHALL NOT fall back to another provider or account.

#### Scenario: Reconnect to a job after changing accounts

- **WHEN** the user reconnects to an unfinished job after selecting a different ChatGPT account
- **THEN** the job continues to use the account registration saved with the job

#### Scenario: A bound provider is unavailable

- **WHEN** the saved provider, model, or account cannot be restored
- **THEN** OCR does not start and the job remains resumable
- **AND** the interface explains that the saved selection must be restored or explicitly changed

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

#### Scenario: Export a fully completed legacy job

- **WHEN** a legacy job has no unfinished pages
- **THEN** the user can review and export its saved transcription without choosing a provider
