# Proposal

## Why

The new issue-to-dev workflow creates one short-lived branch per issue, but the repository guide does not say when to remove these branches. Stale local and remote branches will accumulate without a clear cleanup rule.

## What Changes

- Document deletion of a short-lived issue branch locally and remotely after its PR is merged and no active worktree needs it.
- Preserve the long-lived `dev` and `main` branches.

## Capabilities

### New Capabilities

None. This change only clarifies contributor workflow.

### Modified Capabilities

None.

## Impact

- Root AGENTS.md Git workflow guidance