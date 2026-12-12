# Proposal

## Why

A transcript can contain the same comments as a folder index. Its own export marker can also survive edits made in Obsidian. Before writing, the exporter needs to detect those edits and distinguish managed index markers from examples. An unsafe index path can block a usable fallback.

## What Changes

- Add a SHA-256 fingerprint to generated transcripts. Preserve any file with a missing or mismatched fingerprint.
- Keep marked transcripts out of index selection even when their frontmatter changes. Ignore marker text in fenced code and HTML `<pre>` blocks, including files with a UTF-8 BOM.
- Treat unsafe index paths as unavailable. Return HTTP 409 when a circular link blocks a transcript or no safe index path remains.

## Capabilities

### New Capabilities

### Modified Capabilities

- `vault-export` gains stricter ownership checks and handles unsafe destinations during preflight.

## Impact

The export service and the transcript template change. Export conflicts use the existing job API response.
