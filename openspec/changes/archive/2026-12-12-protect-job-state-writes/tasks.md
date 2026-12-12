# Tasks

## 1. Make writes safe

- [x] 1.1 Lock each complete JobStore update within the application process.
- [x] 1.2 Use unique same-directory temporary files and clean them up if writing or replacement fails.
- [x] 1.3 Add regression cases for concurrent job updates, temporary-file collisions, and cleanup after write or replacement failure.

## 2. Verify persistence behavior

- [x] 2.1 Run focused store/config tests and the backend suite against the resolved Python environment.
- [x] 2.2 Exercise `JobStore.save_page_markdown` and `set_status` concurrently across store instances and verify neither update is lost.
