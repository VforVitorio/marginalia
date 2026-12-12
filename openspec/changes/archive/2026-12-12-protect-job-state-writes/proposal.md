# Proposal

## Why

The OCR runner and synchronous API edit routes can update the same job record concurrently. JobStore performs full-record load-modify-write operations without a lock, and the shared temporary filename in the atomic writer can collide across simultaneous writes.

## What Changes

- Serialize complete JobStore record mutations within the single application process.
- Give each atomic file write a unique temporary path in the destination directory.
- Clean up abandoned temporary files when a write fails.

## Capabilities

### New Capabilities

None. This change hardens persistence without changing job behavior.

### Modified Capabilities

None.

## Impact

- `backend/marginalia/jobs/store.py`
- `backend/marginalia/config.py`
- Backend persistence tests