# Design

## Context

JobStore is synchronous and is called both on the event loop and from FastAPI's thread pool. The current atomic writer uses a predictable temporary path per destination. The application is a single local process.

## Goals / Non-Goals

**Goals:** Prevent concurrent single-process mutations from overwriting one another and make each file replacement use a unique temporary path.

**Non-Goals:** Multi-process or multi-host coordination, database migration, or changing the job record format.

## Decisions

- Use a store-level reentrant lock around each complete load-modify-write operation. A single lock is sufficient for the current one-user application and avoids lock-registry lifecycle code.
- Create atomic-write temporary files in the destination directory with unique names, flush and close them, then replace the destination.
- Remove any temporary file on failure and leave the prior destination intact.

## Risks / Trade-offs

- The store-level lock serializes writes for different jobs. This is acceptable for the current single-user application; per-job locks can be considered if measured write contention becomes material.
- Atomic replace behavior is filesystem-dependent; keep the temporary file on the same filesystem as its destination.