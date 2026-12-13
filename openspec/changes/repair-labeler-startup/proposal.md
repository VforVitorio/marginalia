# Proposal

## Why

GitHub's default policy blocks `pull_request_target` in this public repository before the Labeler job starts. The workflow therefore fails with `startup_failure` and leaves eligible pull requests without area labels.

## What Changes

- Run Labeler after CI completes by using `workflow_run`.
- Match only open pull requests with the same repository, branch, and head commit as the workflow run, targeting `main` or `dev`.
- Support same-repository push runs for conflicted pull requests and a repository-writer manual fallback dispatched from `main`.
- Read pull request metadata through the GitHub API without checking out pull request code or consuming workflow artifacts.
- Verify the resolver with local cases and verify the live workflow after the change reaches `main`.

## Capabilities

### New Capabilities

None. This change restores repository automation and does not add product behavior.

### Modified Capabilities

None. Product requirements do not change. The change opts out of product specs in `.openspec.yaml`.

## Impact

The change affects `.github/workflows/labeler.yml`, its GitHub Actions permissions, and the timing of area-label synchronization for pull requests targeting `main` and `dev`.
