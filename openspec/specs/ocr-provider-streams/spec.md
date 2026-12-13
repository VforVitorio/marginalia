# ocr-provider-streams Specification

## Purpose

Define provider stream completion and failure behavior so incomplete OCR stays explicit and retryable.

## Requirements

### Requirement: Detect unsuccessful provider streams

The OpenAI-compatible adapter SHALL raise a typed OCR stream failure when a provider reports an SSE error, sends an unsuccessful finish reason, or closes the response without a completion signal. The adapter SHALL accept `[DONE]` or a clean close after a `stop` finish reason as successful completion.

#### Scenario: An HTTP 200 stream reports an error after text

- **WHEN** a provider streams partial transcription text and then sends a top-level error object or an SSE event named `error`
- **THEN** the adapter SHALL raise the typed OCR stream failure

#### Scenario: The response ends before completion

- **WHEN** a provider closes the response after text without sending `[DONE]` or a `stop` finish reason
- **THEN** the adapter SHALL raise the typed OCR stream failure

#### Scenario: The provider reaches its output limit

- **WHEN** a provider sends a `length` finish reason
- **THEN** the adapter SHALL raise the typed OCR stream failure even if the response ends with `[DONE]`

#### Scenario: The provider signals successful completion

- **WHEN** the provider sends `[DONE]` or cleanly closes the response after a `stop` finish reason
- **THEN** the adapter SHALL complete the page stream normally

### Requirement: Keep failed pages available for retry

The OCR job SHALL emit a terminal error and leave the current page incomplete when the provider stream fails. The current review session SHALL retain text already streamed for that page as incomplete.

#### Scenario: A page fails after yielding text

- **WHEN** the provider stream fails after emitting text for a page
- **THEN** the OCR job SHALL emit an error and SHALL omit the completion events for that page and job
- **AND** the current review session SHALL retain the already-streamed text

#### Scenario: The failed job is retried

- **WHEN** OCR is run again after a provider stream failure
- **THEN** the job SHALL retry the incomplete page and skip previously completed pages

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
