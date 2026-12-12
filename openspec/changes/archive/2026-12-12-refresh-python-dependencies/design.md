# Design

## Context

The project requires Python 3.12 or newer and locks development/runtime dependencies with uv. The lock currently resolves some packages below their declared minimums. Production OCR requests use httpx in two backend modules. FastAPI TestClient is a separate development-only path.

## Goals / Non-Goals

**Goals:** Resolve the known Python OSV findings, keep the manifest and lock consistent, preserve Python 3.12 support, and remove the TestClient fallback warning.

**Non-Goals:** Migrate production HTTP requests from httpx to httpx2, adopt PyMuPDF 2.x, or change OCR behavior.

## Decisions

- Keep PyMuPDF below 2.0 because the 2.x line adds unrelated analysis/runtime dependencies and the app only uses the native PDF rendering API.
- Constrain the Claude SDK's MCP dependency to maintained 1.x because MCP 2.x changes its API and protocol surface.
- Add httpx2 only to the development dependency group. Starlette selects it for TestClient when installed, while `OpenAICompatEngine` and model status probes retain the current production client.
- Regenerate the lock through uv and verify it against Python 3.12.

## Risks / Trade-offs

- New FastAPI and Uvicorn releases can change request and streaming behavior. Backend tests and a live local API smoke check cover the used paths.
- httpx2 changes only the test transport path. TestClient requests and the existing async production client must both be exercised.