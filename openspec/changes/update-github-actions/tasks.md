# Tasks

## 1. Update workflow actions

- [x] 1.1 Update all CodeQL steps to v4.39.6; verify the action references are consistent.
- [x] 1.2 Update setup-node in CI and both release workflows to v7.2.0; verify Node 20 and npm cache settings remain.
- [x] 1.3 Update labeler to v7.0.0; verify its config and permissions are unchanged.

## 2. Verify workflow compatibility

- [x] 2.1 Parse every modified workflow and inspect the complete diff.
- [ ] 2.2 Verify the frontend build and action-specific CI checks pass.
- [ ] 2.3 Close superseded Dependabot Action PRs after this issue branch has merged into dev.