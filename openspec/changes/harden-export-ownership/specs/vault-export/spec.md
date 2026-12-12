# Spec Delta

## ADDED Requirements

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
