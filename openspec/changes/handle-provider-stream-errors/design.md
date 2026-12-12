# Design

## Context

The OpenAI-compatible adapter yields transcription fragments to the job service. Returning normally tells the service to save the accumulated text and mark the page done. Raising an exception uses the existing job error path and leaves that page eligible for retry.

## Goals / Non-Goals

**Goals**

- Distinguish provider failures and incomplete responses from successful streams.
- Keep streamed text visible in Review and leave completed pages available for a retry.

**Non-Goals**

- Store failed OCR fragments on disk.
- Change retry controls, runner lifecycle, or the job event format.

## Decisions

- Accept the `[DONE]` marker or a clean close after a `stop` finish reason. After a `stop` frame, keep reading so that a later provider error still fails the page.
- Raise a typed OCR stream failure for provider error frames, unsuccessful finish reasons, and a clean close without a completion signal. The job service reports an actionable message without copying the provider's raw error into the job stream.
- Keep the failed attempt's fragments in the live job events. The page stays incomplete on disk, so retrying the job starts that page from its image.

## Risks / Trade-offs

A compatible provider that returns only text and closes the response without either completion signal will now fail the page. A close alone cannot distinguish a valid transcription from a transport interruption.
