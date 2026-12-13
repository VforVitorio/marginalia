# Spec Delta

## ADDED Requirements

### Requirement: Compare conflicting transcripts before saving a copy

When ordinary export conflicts with an existing readable Markdown transcript, the application SHALL show the existing note and the Markdown it would generate. It SHALL show the name of an available sibling copy. A preview SHALL leave the vault untouched. Preview and copy SHALL use the folder saved in settings and reject a vault path in their request bodies. Requests with a non-loopback HTTP host SHALL be rejected.

#### Scenario: An existing note conflicts with the transcript

- **WHEN** a Markdown file blocks the transcript destination and cannot be verified as the unedited export
- **THEN** the user can view the existing and generated Markdown and compare their differences
- **AND** the app shows the proposed filename for a separate copy
- **AND** requesting this preview writes no files

#### Scenario: The selected export folder cannot be saved

- **WHEN** the app cannot persist the selected export folder after a conflict
- **THEN** it shows a retryable error and does not request the comparison

#### Scenario: The request uses a non-loopback HTTP host

- **WHEN** a request to compare or save a copy uses a non-loopback HTTP host
- **THEN** the app refuses the request before reading the note or writing a copy

#### Scenario: The job ID is invalid

- **WHEN** a request to compare or save a copy uses a job ID that is not exactly 32 lowercase hexadecimal characters
- **THEN** the app returns HTTP 422 before reading any job data

### Requirement: Save the reviewed transcript as a separate copy

The app SHALL write only the reviewed transcript to the proposed free sibling path. It SHALL refuse to write if the existing note or the generated content has changed, the proposed path is occupied, or the destination traverses a symbolic link under the selected folder. On POSIX, the copy SHALL grant at most read and write permissions to its owner. The app SHALL preserve the original bytes and any folder indexes.

#### Scenario: The user confirms a current comparison

- **WHEN** the displayed notes and copy path still match the current export and the destination is free
- **THEN** the app creates a single Markdown file at that path and leaves the existing note and any folder indexes untouched

#### Scenario: The comparison is stale

- **WHEN** the saved vault, the existing Markdown, the generated Markdown, or the availability of the proposed copy path changes before confirmation
- **THEN** the app refuses to write the copy and lets the user refresh the comparison

#### Scenario: A path is unsafe or the conflict cannot be previewed

- **WHEN** the original is a symbolic link, an unreadable note, or the export would use a linked directory under the selected folder or escape that folder
- **THEN** the app refuses preview and save without changing vault files
