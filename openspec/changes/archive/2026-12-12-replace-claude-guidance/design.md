# Design

## Context

The current CLAUDE.md is the only project-specific guidance file. It describes the architecture and commands, but its Git section conflicts with the newly approved dev integration flow. The global operating agreement remains supplied outside the repository and must not be copied into project guidance.

## Goals / Non-Goals

**Goals:** Keep one tool-agnostic repository instruction file, preserve accurate project guidance, and reflect the current issue-to-dev-to-main delivery flow.

**Non-Goals:** Change global Codex or Claude routing, add personal memory, or rewrite user-facing documentation.

## Decisions

- Use a root AGENTS.md as the canonical project-specific guidance file.
- Carry forward only facts and rules that apply to this repository.
- Update repository links and OpenSpec references before deleting CLAUDE.md.
- Preserve the existing no-AI-attribution rule and all English-in-repository conventions.

## Risks / Trade-offs

- Removing CLAUDE.md can break stale links or automation that names it. Search the complete repository and update every active reference before deletion.
- Global instructions and repository-specific rules have different scopes. Keep global routing and memory rules out of AGENTS.md.