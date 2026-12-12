# ocr-review-lifecycle Specification

## Purpose

Define how OCR review jobs recover across interruptions, preserve edits, and gate export until data is saved.

## Requirements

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

### Requirement: Restore the active job after a browser reload

The app SHALL persist the active job's ID, name, and page count in browser storage when a job is created. It SHALL open Review on reload and load the job's transcript from the API. It SHALL clear the stored reference after the user finishes the workflow or forgets the job. Transcript text and credentials SHALL remain on the server.

#### Scenario: The saved job is unavailable

- **WHEN** Review cannot load the saved job
- **THEN** it shows a load error and offers a retry and a return to Import
- **AND** it keeps the stored reference unless the user forgets the job or opens another notebook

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

### Requirement: Edit a page when OCR cannot overwrite the edit

Review SHALL keep completed pages editable. It SHALL keep unfinished pages read-only while OCR is running or disconnected and unlock them after a confirmed Stop or provider error.

#### Scenario: Select a queued page during OCR

- **WHEN** the user views an unfinished page before OCR starts it
- **THEN** Review keeps the page read-only so an edit cannot race the pending OCR write

#### Scenario: Edit the stopped transcript

- **WHEN** a user edits the incomplete prefix after Stop
- **THEN** Review saves the edit and includes the saved text in any subsequent partial export

#### Scenario: Review an interrupted transcription

- **WHEN** the provider fails during a page
- **THEN** Review unlocks the editor and retains the visible OCR text so the user can review it and retry

#### Scenario: Reload after saving an edit to a failed job

- **WHEN** a user reloads Review after saving a correction to an incomplete page in a failed job
- **THEN** Review restores the correction and offers Retry OCR
- **AND** OCR remains idle until the user chooses Retry OCR

#### Scenario: Edit from a stale Review tab

- **WHEN** one tab resumes a stopped job and another tab tries to edit a page that is still incomplete
- **THEN** the API returns HTTP 409 while OCR is pending or running
- **AND** the stale edit leaves the saved transcription intact

#### Scenario: OCR finishes before a delayed edit arrives

- **WHEN** an edit made against an incomplete page arrives after OCR has marked the page complete
- **THEN** the API compares the expected completion flag with the stored flag and returns HTTP 409
- **AND** Review keeps the unacknowledged draft and the export contains the completed OCR text

#### Scenario: Two tabs edit the same saved transcript

- **WHEN** a saved page changes before an edit based on its old text reaches the API
- **THEN** the API compares the expected text with the stored text and returns HTTP 409
- **AND** Review retains the draft and the page retains its acknowledged text

#### Scenario: Edit the last visible prefix after a provider failure

- **WHEN** a provider failure leaves the visible prefix different from the saved incomplete page
- **THEN** Review keeps the visible prefix and uses the refreshed saved text for the next edit
- **AND** Review requires the edit to be acknowledged before enabling Retry OCR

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

- **WHEN** the job cannot yet be exported and Review has no pending work
- **THEN** the step indicator prevents forward navigation to Export and keeps backward navigation available

#### Scenario: Leave Review during a save or lifecycle request

- **WHEN** a save is scheduled, in flight, or has failed, or a Stop or Resume request is pending
- **THEN** Back and the step indicator keep the current Review open until the save succeeds or a Stop or Resume request finishes
- **AND** export stays unavailable until the current transcription is saved
- **AND** after a failed save, the user can retry the save or explicitly forget the job

#### Scenario: Export from an ineligible job

- **WHEN** export is requested for a pending, running, or failed job or a stopped job with no saved transcription
- **THEN** the API returns HTTP 409 without writing a note
