# Proposal

## Why

The requested delivery flow requires issue branches to target `dev`, with validated groups moving from `dev` to `main`. The current guide and workflow filters assume trunk-based work on `main`, and no OpenSpec project structure exists yet.

## What Changes

- Create `dev` from the current `main` baseline.
- Run CI, OSV-Scanner, and CodeQL on pushes and pull requests to `dev` as well as `main`.
- Document one issue per branch and pull request to `dev`, followed by grouped pull requests from `dev` to `main`.
- Initialize OpenSpec with the core profile and spec-driven schema for English change artifacts.

## Capabilities

### New Capabilities

None. This change affects contributor workflow and CI triggers, not product behavior.

### Modified Capabilities

None.

## Impact

- `.github/workflows/ci.yml`
- `.github/workflows/codeql.yml`
- `.github/workflows/osv-scanner.yml`
- `AGENTS.md`
- OpenSpec project configuration