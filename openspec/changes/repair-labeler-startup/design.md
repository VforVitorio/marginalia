# Design

## Context

See proposal.md for the motivation. The workflow must run from the trusted default branch with write permission for pull request labels. The event payload can describe a fork or a branch push that is not associated with a pull request, so the workflow must validate repository, branch, commit, base, and open state before labeling.

## Goals / Non-Goals

**Goals:**

- Keep area labels synchronized after eligible CI runs.
- Support a repository-writer fallback when an eligible pull request has no matching run.
- Use repository metadata only and keep the token permissions narrow.

**Non-Goals:**

- Change area-label definitions or CI behavior.
- Execute or inspect pull request code, or download workflow artifacts.
- Guarantee label freshness while a pull request changes during a run.

## Decisions

### Trigger from completed CI runs

Use `workflow_run` for the CI workflow after it completes. This runs the Labeler from the repository's default branch with a write-capable token, while avoiding the blocked `pull_request_target` trigger. Also allow a manual dispatch whose workflow ref is `main`.

### Match the exact open pull request

For a pull request run, query open pull requests for the workflow run's source owner and branch. Keep only entries whose source repository ID, branch, head SHA, base repository ID, and base branch match the run and repository. Accept only `main` and `dev` as base branches. For a same-repository push run, apply the same checks so a conflicted pull request can still receive labels. For manual dispatch, parse a positive safe integer, fetch that pull request, and require it to be open in this repository with base `main` or `dev`.

Alternatives such as trusting an event's associated pull request list were rejected because it may be absent, especially for fork runs. Matching the exact SHA also prevents labeling a newer pull request revision based on an older CI run.

### Keep execution isolated from pull request contents

Grant `contents: read` and `pull-requests: write`. Do not check out a branch or consume workflow artifacts. The workflow script is loaded from the trusted default branch and uses the GitHub API to inspect metadata before invoking Labeler.

## Risks / Trade-offs

- A pull request can change after matching and before Labeler finishes. The exact-SHA filter narrows this race; a later CI run will reconcile labels for the newer revision.
- The GitHub-hosted `workflow_run` path cannot be fully exercised until the workflow is on `main`. Keep issue #246 open until an eligible real run applies labels.
- A writer can manually dispatch for an eligible pull request. The workflow validates its state and base before labeling, but the caller remains responsible for choosing the intended pull request number.

## Migration Plan

After merging to `main`, observe the next eligible CI completion and confirm the matching pull request receives its configured labels. Then dispatch the manual fallback from `main` for an eligible open pull request and confirm it succeeds. If either path fails, use manual label edits as a temporary fallback while fixing the workflow.

## Open Questions

None.
