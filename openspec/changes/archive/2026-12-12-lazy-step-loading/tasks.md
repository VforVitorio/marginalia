# Tasks

## 1. Load workflow steps on demand

- [x] 1.1 Make Review and Export lazy at their step boundary and verify that Import has no static path to either step module.
- [x] 1.2 Add the visible status inside the step container and verify that it has status semantics and leaves the shell available.

## 2. Verify the production workflow

- [x] 2.1 Build the baseline and the change with the same Vite warning threshold. Record the entry and deferred chunk sizes and compare cold-cache initial JavaScript transfer.
- [x] 2.2 In a browser, verify the step requests and loading status with delayed module responses. Import a notebook, check Review streaming and provider controls, and complete an export with the same job.
- [x] 2.3 Reload with an active job and verify that Review restores it. Check that the navigation lock still holds while a page edit is saving.
