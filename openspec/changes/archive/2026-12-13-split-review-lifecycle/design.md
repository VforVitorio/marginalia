# Design

## Context

Review holds the current OCR view and the last persisted text used by compare-and-swap writes. The two values can differ after a failed stream or while an edit is pending. The initial fetch and stream snapshots both update the saved baseline.

## Goals / Non-Goals

Keep OCR transitions in one place. Make the save queue followable from a local edit through the debounced request and its acknowledgement. The existing screen, API and persisted job format are outside the scope of the refactor.

## Decisions

- Keep the two hooks beside Review. The OCR hook owns the page state, initial fetch, frame buffer and stream. The save hook owns the local edit marker, saved baseline, debounce and per-page request chain.
- Pass OCR snapshots and page indices through named hooks. The OCR hook can revise the saved baseline without reading or mutating the queue directly.
- Keep export and navigation readiness where the screen and App meet. Maintain the existing layout effects and stable editor callback.
- Keep the existing reducer and stream transport. They already define the boundaries for event application and SSE I/O.

## Risks / Trade-offs

- A changed event order could lose in-flight text or use a stale compare-and-swap base. Preserve synchronous frame flushes and per-page request serialization. Exercise a provider failure, a delayed save and a stale second tab.
- Splitting cleanup could drop a debounced edit or allow a later display update. Keep clearing timers and dispatching their pending saves on unmount, and cancel the display frame in the OCR hook.
