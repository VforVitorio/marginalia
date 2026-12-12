# Proposal

## Why

Exporting `Algebra/Algebra.pdf` and then `Algebra/Leccion 2.pdf` as separate jobs can replace the first transcript with a folder index. The index name changes because the exporter picks it from the notebooks in each request.

## What Changes

- Give every non-root folder a stable index path and point parent links to that path.
- Track the link list inside a Marginalia-owned block so later exports can add links while preserving surrounding Markdown.
- Check the entire export for path conflicts before writing any notes. Return a conflict with the affected path.
- Leave unmarked vault notes in place, including existing folder indexes.

## Capabilities

### New Capabilities

- `vault-export` covers mirrored transcripts and optional Obsidian folder indexes.

### Modified Capabilities

## Impact

The structure planner, vault writer, and job export endpoint change. Existing folder indexes may need to be moved before Marginalia can use its stable path. The endpoint returns HTTP 409 for conflicting destinations.
