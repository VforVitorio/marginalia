# Tasks

## 1. Ownership checks

- [x] 1.1 Store a transcript fingerprint and require an exact match before replacing an existing file. Cover initial exports, unchanged re-exports, edited files, and legacy files without fingerprints.
- [x] 1.2 Preserve literal index blocks in transcripts with edited frontmatter, fenced code, and HTML preformatted blocks. Cover BOMs and wrapped multiline HTML tags in the export tests.

## 2. Destination checks

- [x] 2.1 Check index candidates without following links at output filenames. Add regressions for safe fallback selection and conflicts before any note is written, including HTTP 409 through the export endpoint.

## 3. Verification

- [x] 3.1 Run the export and API regressions, including destination conflicts for stopped jobs with a saved transcription.
