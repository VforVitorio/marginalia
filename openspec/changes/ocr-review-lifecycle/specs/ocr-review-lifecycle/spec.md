## ADDED Requirements

### Requirement: Reconnect to OCR

Review SHALL restore the latest completed pages and the active page's current OCR prefix when it connects. It SHALL apply only the deltas generated after that snapshot and preserve edits made in the current Review session.

#### Scenario: Reconnect during a page

- **WHEN** Review connects while a page is streaming and earlier pages are already saved
- **THEN** each completed page appears once
- **AND** the active page shows its full current prefix followed by subsequent text
- **AND** a page edited in the current Review session retains its edited text

#### Scenario: Close Review during OCR

- **WHEN** the connection closes without a Stop request
- **THEN** the background runner continues and persists completed pages

#### Scenario: Keep a quiet stream open

- **WHEN** no OCR data frame is ready before the keep-alive timer expires
- **THEN** the transport sends a keep-alive comment
- **AND** it delivers the data frames in the order emitted by the runner

### Requirement: Stop and resume OCR

Stop SHALL cancel the background runner, preserve completed pages, and persist the generated text of the active page as incomplete. The job SHALL persist its stopped status after cancellation finishes. Resuming SHALL start from the first incomplete page and replace its old OCR prefix.

#### Scenario: Stop during a page

- **WHEN** a user stops OCR after it has generated text for an unfinished page
- **THEN** the job remains resumable with the unfinished page's text saved
- **AND** completed pages and their edits remain saved
- **AND** connected Review screens show Stopped once the runner has finished stopping

#### Scenario: Reopen a stopped job

- **WHEN** a user reloads Review for a stopped job
- **THEN** Review shows the saved transcription and the Resume action
- **AND** the job remains stopped until the user resumes it

#### Scenario: Resume after Stop

- **WHEN** the user resumes a stopped job
- **THEN** OCR skips completed pages and starts the incomplete page from the beginning

### Requirement: Edit a page outside active streaming

Review SHALL make transcript editing available whenever the page is not streaming.

#### Scenario: Edit the stopped transcript

- **WHEN** a user edits the incomplete prefix after Stop
- **THEN** Review saves the edit and includes the saved text in any subsequent partial export

#### Scenario: Review an interrupted transcription

- **WHEN** the provider fails during a page
- **THEN** Review unlocks the editor and retains the visible OCR text so the user can review it and retry

### Requirement: Export persisted transcription

Review SHALL allow export only after OCR completes or Stop is confirmed, and only after all edits have been saved successfully. It SHALL label the action as partial when a stopped job contains a completed page or saved partial text. The Export button and the step indicator SHALL enforce the same readiness rule. The export API SHALL accept completed jobs and stopped jobs with saved transcription.

#### Scenario: Export from a stopped job

- **WHEN** a stopped job has saved transcription and no outstanding edits
- **THEN** Review offers partial export
- **AND** the export includes the saved text in source page order, including any saved incomplete prefix

#### Scenario: An edit is still unsaved

- **WHEN** a page edit is waiting to save, in flight, or has failed
- **THEN** Review keeps Export disabled until that edit has been saved successfully

#### Scenario: Navigate before export is ready

- **WHEN** the job cannot yet be exported
- **THEN** the step indicator prevents forward navigation to Export and keeps backward navigation available

#### Scenario: Export from an ineligible job

- **WHEN** export is requested for a pending, running, or failed job or a stopped job with no saved transcription
- **THEN** the API returns HTTP 409 without writing a note
