# Tasks

## 1. Folder index plans

- [x] 1.1 Carry child folder paths in index plans and document how the exporter selects an index path. Update the mapper assertions for nested folders and eponymous notebooks.

## 2. Destination selection and writes

- [x] 2.1 Check destinations before writing, reuse only owned indexes, and update managed links in place. Add export regressions for both Algebra job orders, retained links and Markdown, and conflicts that leave the vault untouched.
- [x] 2.2 Return HTTP 409 with the destination on an export conflict. Cover the two-job export and a blocked destination through the job export endpoint.
