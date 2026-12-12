# Proposal

## Why

An OpenAI-compatible provider can start an HTTP 200 response with transcription text and report a failure in a later SSE frame. The adapter treats an error object without choices as an empty delta, so OCR can save a fragment as a complete page.

## What Changes

- Fail the current OCR attempt when the provider reports a stream error or closes before signalling completion.
- Keep any text already streamed visible in the current Review session. Leave the failed page incomplete so reopening the job can retry it.
- Cover the HTTP 200 failure path and the retry with a provider response that uses the normal chat completions format.

## Capabilities

### New Capabilities

- `ocr-provider-streams` defines how OpenAI-compatible stream outcomes affect OCR pages.

### Modified Capabilities

None.

## Impact

The change affects the OpenAI-compatible OCR adapter and the job service's error message. The Review UI receives the existing terminal error event.
