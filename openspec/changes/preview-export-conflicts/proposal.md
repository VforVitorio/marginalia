# Proposal

## Why

When a transcript destination belongs to the user or has been edited, export safely stops. Reviewers need to compare the saved note with the new transcription and choose a separate file without leaving the app.

## What Changes

- Offer a comparison with the existing Markdown, the generated Markdown, and the proposed copy filename.
- Save the reviewed transcription as a new note only while its comparison still matches.
- Preserve the original note and existing folder indexes.

## Capabilities

### New Capabilities

### Modified Capabilities

- `vault-export` adds a comparison and a save-as-copy action for transcript conflicts.

## Impact

The job export API and Export screen gain a narrowly scoped recovery path.
