# Design

## Context

`main` is protected and hosts Release Please. The new `dev` branch is the integration target. The workflow bootstrap PR itself cannot receive the new `dev` CI triggers until it is merged, so its required checks must be verified locally before merge and confirmed by a push run afterward.

## Goals / Non-Goals

**Goals:** Run CI and security scans on `dev`, document issue branches and grouped release PRs, and keep OpenSpec artifacts with each issue change.

**Non-Goals:** Change release versioning, bypass main branch protection, or alter the CI job definitions.

## Decisions

- Create `dev` from the current `main` commit so it starts with the latest release baseline.
- Keep one branch and one PR per issue, with PRs targeting `dev`.
- After a reviewed batch merges into `dev`, open a grouped PR from `dev` to `main`; retain the existing merge-commit history required by Release Please.
- Add `dev` to the push and pull request branch filters for CI, CodeQL, and OSV-Scanner. Keep the existing main checks and schedules.
- Initialize OpenSpec with the core profile and spec-driven schema. Each issue branch carries its own scoped change artifacts.

## Risks / Trade-offs

- The bootstrap PR does not receive the new `dev` checks before merge. Run the existing CI commands locally, then confirm the newly enabled checks pass on the first `dev` push.
- The dev branch can drift from main between releases. Grouped PRs must be refreshed from the latest main before merge.

## Migration Plan

Create `dev` from main, merge the workflow bootstrap PR into dev, verify CI and security scans run on dev, then route subsequent issue PRs to dev. Merge reviewed release batches from dev into main only when all required checks are green.