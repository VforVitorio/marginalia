# Proposal

## Why

A transcript can contain the same comments as a folder index, and a handwritten note can have the same frontmatter as a transcript. Export needs to verify ownership before replacing either file. It also needs to check each index path independently so an unsafe link cannot block a usable fallback.

## What Changes

- Add an ownership marker to generated transcripts and require the generated page structure to recognize an unmarked legacy transcript.
- Recognize the managed index block in its Markdown context.
- Treat unsafe index paths as unavailable. Return HTTP 409 when a circular link blocks a transcript or no safe index path remains.

## Capabilities

### New Capabilities

### Modified Capabilities

- `vault-export` gains stricter ownership checks and handles unsafe destinations during preflight.

## Impact

The export service and the transcript template change. Export conflicts use the existing job API response.
