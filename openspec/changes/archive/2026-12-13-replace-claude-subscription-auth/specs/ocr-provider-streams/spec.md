# Spec Delta

## ADDED Requirements

### Requirement: Stream Claude image OCR through the user's Anthropic API key

When the Claude provider is selected, the application SHALL send the page image and transcription prompt to the public Anthropic Messages API using the user's own API key. It SHALL stream text deltas to the OCR engine consumer and SHALL treat provider errors or a stream without a successful message stop event as an incomplete page.

#### Scenario: Anthropic completes image transcription

- **WHEN** the Anthropic stream emits text deltas followed by a successful message stop event
- **THEN** the engine emits the text deltas and completes normally

#### Scenario: Anthropic reports an error after partial text

- **WHEN** the Anthropic stream reports an error after emitting text for a page
- **THEN** the engine raises the typed provider stream failure
- **AND** the OCR job leaves the page incomplete and available for retry

#### Scenario: Anthropic closes without successful completion

- **WHEN** the Anthropic stream closes without a successful message stop event
- **THEN** the engine raises the typed provider stream failure
- **AND** the OCR job does not mark the page complete

#### Scenario: Claude has no API key

- **WHEN** Claude is selected without a configured Anthropic API key
- **THEN** provider status reports that a key is required
- **AND** no OCR request is sent
