# Tasks

## 1. Detect provider stream failures

- [x] 1.1 Handle SSE error frames, completion signals, and premature ends in the OpenAI-compatible adapter.
- [x] 1.2 Report provider stream failures through the existing job error path.

## 2. Cover failure and retry

- [x] 2.1 Add regression coverage for HTTP 200 responses with provider errors and premature endings, including partial text, persisted job state, and retry.
- [x] 2.2 Validate the OpenSpec change.
- [x] 2.3 Exercise the job stream through the FastAPI route against a local HTTP SSE provider and verify retry completion.
