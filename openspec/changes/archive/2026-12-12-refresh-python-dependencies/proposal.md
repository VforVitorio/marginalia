# Proposal

## Why

The Python lockfile is stale and the scheduled OSV scan identifies vulnerable transitive versions. The current FastAPI TestClient fallback also emits a Starlette deprecation warning because the test environment does not install httpx2.

## What Changes

- Raise direct dependency floors to the current compatible releases and regenerate uv.lock.
- Keep Python `>=3.12`, PyMuPDF on 1.x, and Claude SDK's MCP dependency on maintained 1.x.
- Add httpx2 to the development group so Starlette TestClient uses its maintained transport without changing the production HTTP client.

## Capabilities

### New Capabilities

None. This change updates dependency maintenance and test tooling without intending to change product behavior.

### Modified Capabilities

None.

## Impact

- `pyproject.toml` and `uv.lock`
- Backend CI dependency audit and tests