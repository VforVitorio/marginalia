# Design

## Context

AGENTS.md defines issue branches targeting dev and grouped release PRs from dev to main. Worktrees are used during implementation, so branch deletion must wait until the active worktree no longer needs the branch.

## Goals / Non-Goals

**Goals:** Define a simple cleanup point for short-lived local and remote branches.

**Non-Goals:** Delete long-lived integration branches, automate destructive cleanup, or remove worktrees owned by another active task.

## Decisions

- Delete an issue branch locally and from origin after its PR is merged and no active worktree needs it.
- Keep dev and main.

## Risks / Trade-offs

- Deleting too early can interrupt verification or follow-up work. The cleanup rule is conditioned on no active worktree depending on the branch.