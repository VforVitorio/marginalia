# Tasks

## 1. Restore Labeler workflow startup

- [x] 1.1 Replace the blocked `pull_request_target` trigger with `workflow_run` after CI and a manual dispatch from `main`; verify the workflow parses and the event conditions are restricted as designed.
- [x] 1.2 Match only open pull requests with the exact source repository, branch, head SHA, repository, and `main` or `dev` base; verify the resolver rejects mismatched and closed pull requests.
- [x] 1.3 Keep the workflow metadata-only with `contents: read` and `pull-requests: write`, no checkout, and no artifact download; verify the workflow contains no code or artifact execution path.

## 2. Verify labeling behavior

- [x] 2.1 Run local resolver cases for eligible pull request, same-repository push, and manual dispatch events, plus invalid repository, SHA, base, closed pull request, and non-integer inputs; verify accepted numbers and rejected cases.
- [ ] 2.2 After the workflow reaches `main`, observe an eligible real CI completion and manual dispatch; verify both runs apply configured labels to an open pull request targeting `main` or `dev`.

## Workflow follow-up

- Archive this change after task 2.2 is verified and the change reaches `main`.
