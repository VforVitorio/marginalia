# Proposal

## Why

Review currently owns OCR events, storage preconditions, save timers and the screen. Separating the two kinds of asynchronous work makes it easier to follow a change in OCR state or track a pending edit.

## What Changes

- Extract job loading, OCR events, and Stop, Resume, and Reconnect into a Review hook.
- Extract persisted edit bases and serialized page saves into a second hook.
- Keep the screen responsible for page selection, rendering, and reporting export and navigation readiness.

## Capabilities

No capability requirements change. This refactor uses `skip_specs: true`.

## Impact

Review and two local hooks. The existing job API and OCR Review lifecycle specification apply.
