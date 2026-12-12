# Tasks

## 1. Ownership checks

- [x] 1.1 Mark new transcripts, check generated page structure on legacy re-exports, and add regressions for both legacy and ambiguous notes.
- [x] 1.2 Preserve literal index blocks in transcripts and fenced examples. Cover both cases in the export tests and describe index recognition in the architecture guide.

## 2. Destination checks

- [x] 2.1 Check index candidates without following links at output filenames. Add regressions for safe fallback selection and conflicts before any note is written, including HTTP 409 through the export endpoint.

## 3. Verification

- [x] 3.1 Run the export and API regression tests through their normal entry points.
