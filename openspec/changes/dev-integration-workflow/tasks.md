# Tasks

## 1. Enable the integration workflow

- [x] 1.1 Format the two embedded Python examples and verify `ruff format --check .` passes.
- [x] 1.2 Add `dev` to CI, CodeQL, and OSV push and pull request filters; verify the workflow YAML parses and the diff preserves all existing main triggers.
- [x] 1.3 Update `AGENTS.md` to document issue branches targeting dev and grouped dev-to-main release PRs; verify the prior trunk-only wording is removed.

## 2. Verify the branch model

- [x] 2.1 Validate this OpenSpec change and confirm the project has the core profile and spec-driven schema.
- [ ] 2.2 Run the required local CI checks before merging the bootstrap PR, then confirm CI and security workflows trigger on the first dev push.