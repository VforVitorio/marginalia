# Spec Delta

## Purpose

Exports notebook transcripts into an Obsidian vault and builds folder navigation when the user enables wikilinks.

## ADDED Requirements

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
