# vault-export Specification

## Purpose

Exports notebook transcripts into an Obsidian vault and builds folder navigation when the user enables wikilinks.

## Requirements

### Requirement: Stable folder index paths

Wikilinks exports SHALL use a single index per non-root folder. The first export SHALL prefer `<folder>.md` and use `<folder> (index).md` when the preferred path is occupied. Later exports SHALL reuse a marked index at its existing path.

#### Scenario: An eponymous notebook is exported first

- **WHEN** `Algebra/Algebra.pdf` and then `Algebra/Leccion 2.pdf` are exported as separate jobs with wikilinks
- **THEN** both mirrored notes contain their respective transcripts
- **AND** `Algebra/Algebra (index).md` contains one link to each notebook

#### Scenario: The preferred index has already been created

- **WHEN** a later notebook would occupy an existing marked index path
- **THEN** the export reports a conflict and preserves the marked index and previously exported transcripts

#### Scenario: A child folder uses the suffixed index

- **WHEN** a child folder's preferred index path is occupied
- **THEN** its parent index links to the actual child index at the suffixed path

### Requirement: Index ownership

The exporter SHALL replace only the marked link block of a Marginalia index. It SHALL preserve Markdown outside the block and accumulate each existing and new link once in deterministic order.

#### Scenario: The preferred name belongs to a user note

- **WHEN** an unmarked note occupies the preferred index path
- **THEN** the exporter preserves that note and uses the suffixed index path if available

#### Scenario: A folder index has accumulated links

- **WHEN** a later export updates a marked index with earlier links and prose outside its managed block
- **THEN** the index retains its earlier links and prose and includes the new links without duplicates

### Requirement: Export destination conflicts

The exporter SHALL check all destinations before writing. If two outputs require the same path or an output would replace a note it cannot update, the job export endpoint SHALL return HTTP 409 with the conflicting path.

#### Scenario: Both index paths are occupied

- **WHEN** the preferred and suffixed index paths are both occupied by unmarked notes
- **THEN** the export reports a conflict and writes no files

#### Scenario: A mirrored transcript would replace a user note

- **WHEN** a mirrored transcript destination is occupied by a non-exported Markdown note
- **THEN** the export reports a conflict and leaves the vault files unchanged

#### Scenario: A notebook is exported again

- **WHEN** a transcript generated from the same notebook already occupies the destination
- **THEN** the export can update that transcript at its existing path

### Requirement: Index markers in quoted content

Notes with a transcript header or a transcript marker outside code examples SHALL be ineligible for index updates. The exporter SHALL ignore export markers inside fenced code and HTML `<pre>` blocks, including nested or multiline tags. A UTF-8 BOM at the start of a note SHALL be ignored during index recognition and preserved when writing the file.

#### Scenario: Transcript pages contain a literal index block

- **WHEN** a transcript at an index candidate path contains the index delimiters and link list in its page content
- **THEN** the exporter preserves that transcript and uses another safe index path if available

#### Scenario: An editor changes a transcript's frontmatter

- **WHEN** a marked transcript contains a literal index block and its frontmatter has been edited
- **THEN** the exporter preserves the exact transcript bytes and uses another safe index path if available

#### Scenario: A user note shows a code example of an index

- **WHEN** a user note includes the index delimiters and link list inside fenced code or an HTML `<pre>` block, with or without a UTF-8 BOM
- **THEN** the exporter preserves that note and uses another safe index path if available

### Requirement: Transcript integrity

New transcripts SHALL carry a SHA-256 fingerprint of the full export with the digest field empty. The exporter SHALL replace an existing transcript only when its source matches and its exact bytes verify against that fingerprint.

#### Scenario: A notebook is exported again without a vault edit

- **WHEN** the existing transcript belongs to the same source and its fingerprint matches
- **THEN** export can update that transcript and write the fingerprint of the new export

#### Scenario: A transcript has been edited in the vault

- **WHEN** any bytes in an existing transcript have changed and its fingerprint no longer verifies
- **THEN** the job export endpoint returns HTTP 409 before writing and preserves the edited bytes

#### Scenario: A destination has no verifiable fingerprint

- **WHEN** an existing note or legacy transcript has no verifiable fingerprint
- **THEN** the job export endpoint returns HTTP 409 before writing and preserves the existing file

### Requirement: Symbolic links at export destinations

The exporter SHALL treat symbolic links at output filenames as occupied without following their targets. A circular link in the vault path or a destination directory SHALL produce an export conflict.

#### Scenario: The preferred index path is a symbolic link

- **WHEN** the preferred index filename is a symbolic link and the suffixed path is safe
- **THEN** the exporter uses the suffixed path and preserves the symbolic link

#### Scenario: No safe index path is available

- **WHEN** a symbolic link occupies one index candidate and neither candidate can be used
- **THEN** the job export endpoint returns HTTP 409 before writing any notes

#### Scenario: A circular link blocks a transcript destination

- **WHEN** the mirrored transcript filename or a directory needed to reach it is a circular symbolic link
- **THEN** the job export endpoint returns HTTP 409 before writing any notes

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
