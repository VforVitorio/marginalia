# Design

## Context

CI and release workflows use major tags for most Actions. CodeQL currently pins all three actions to v3. setup-node appears in CI and both release workflows. The labeler workflow uses its v6 major tag with `sync-labels` enabled.

## Goals / Non-Goals

**Goals:** Move the current CodeQL workflow to a supported v4 release, update setup-node and labeler, and retain existing workflow inputs.

**Non-Goals:** Change CI job behavior, Node runtime major version, release timing, label rules, or action pinning policy beyond these upgrades.

## Decisions

- Update all three CodeQL steps together to v4.39.6.
- Use setup-node v7.2.0 and preserve the existing Node 20 selection, npm cache, and lockfile path.
- Use labeler v7.0.0 and preserve existing config and permissions.
- Validate the YAML, Node 20 engine compatibility, frontend build, release asset workflow configuration, and CodeQL analysis jobs.

## Risks / Trade-offs

- The CodeQL action uses a pinned patch and will need Dependabot maintenance for later v4 patches.
- The setup-node v7 release workflow artifacts are not exercised by the ordinary frontend build, so the workflow inputs require direct review.