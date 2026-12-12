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
