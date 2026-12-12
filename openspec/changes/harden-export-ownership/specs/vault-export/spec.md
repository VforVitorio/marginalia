# Spec Delta

## ADDED Requirements

### Requirement: Index markers in quoted content

The exporter SHALL treat a transcript or a note containing the index markers as quoted Markdown as an occupied index path.

#### Scenario: Transcript pages contain a literal index block

- **WHEN** a transcript at an index candidate path contains the index delimiters and link list in its page content
- **THEN** the exporter preserves that transcript and uses another safe index path if available

#### Scenario: A user note shows a fenced example of an index

- **WHEN** a user note includes the index delimiters and link list inside a fenced code block
- **THEN** the exporter preserves that note and uses another safe index path if available

### Requirement: Transcript ownership

New transcripts SHALL carry an ownership marker outside the page content. The exporter SHALL replace an existing transcript only when its source matches and it has the marker or the full legacy transcript structure.

#### Scenario: A user note has matching transcript frontmatter

- **WHEN** an existing note has matching source and page metadata without the ownership marker or the legacy page structure
- **THEN** the job export endpoint returns HTTP 409 and preserves the note

#### Scenario: A generated legacy transcript is exported again

- **WHEN** a same-source unmarked transcript has the generated header and all sequential page sections
- **THEN** export updates the transcript at its existing path and includes the ownership marker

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
