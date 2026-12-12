# workflow-step-loading Specification

## Purpose

Keep Import ready on startup and load the remaining workflow screens when they are needed.

## Requirements

### Requirement: Load workflow steps on demand

The app SHALL show Import on startup when there is no saved active job. It SHALL load Review and Export when the selected workflow step needs them.

#### Scenario: Open Import with a cold cache

- **WHEN** the user opens the app with an empty browser cache and no saved active job
- **THEN** the app shows Import without requesting the Review or Export modules or Review's Markdown and KaTeX assets

#### Scenario: Enter Review or Export for the first time

- **WHEN** the user enters Review or Export with an active job and the selected step has not been loaded
- **THEN** the browser requests the selected step and the assets it needs

#### Scenario: Restore Review on startup

- **WHEN** the user opens the app with a saved active job
- **THEN** the app loads Review for that job
- **AND** the app keeps Export deferred until the user enters it

### Requirement: Show the loading status

The app SHALL show a visible, programmatically identified status in the step area while the selected screen loads.

#### Scenario: A step module loads slowly

- **WHEN** the user enters Review or Export and the selected step module is still loading
- **THEN** the step area shows a loading message that identifies the selected step
- **AND** the workflow navigation and provider controls remain available
- **AND** the selected screen replaces the status when the module is ready

### Requirement: Retain the active workflow during loading

The app SHALL preserve the active job and provider settings while loading a step and navigating between Review and Export.

#### Scenario: Review and export the same job

- **WHEN** the user imports a notebook, opens Review, proceeds to Export, and returns to Review
- **THEN** each step uses the same job
- **AND** Review can receive OCR updates and Export uses the current settings
