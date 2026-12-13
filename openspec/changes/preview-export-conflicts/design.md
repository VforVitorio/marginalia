# Design

## Context

The export service compares saved transcript bytes against a fingerprint and returns HTTP 409 for conflicting destinations. Its original route returns a string detail and writes nothing when it detects a preflight conflict.

## Goals / Non-Goals

Allow recovery for readable transcript conflicts with the same job and destination inputs as normal export. Keep the existing write route and fingerprint rules. Save the copy by itself so the operation cannot change the original, its links or an index.

## Decisions

- Request a read-only comparison through a separate POST. It and copy confirmation accept only the relative subfolder and, for confirmation, the preview token. Save the selected folder through settings before preview and compare the folder in the response with the request the user originally made. The standard export request and its 409 responses stay compatible.
- Derive a sibling path on the server. Compare a token derived from the exact texts, resolved paths and file identities against a new check under the export lock, then create the proposed path exclusively with owner-only permissions on POSIX.
- Show side-by-side exact Markdown and a compact unified diff for ordinary notes. Compare as escaped plain text and bound preview work for unusually large files.
- Require a loopback HTTP host for the preview and confirmation routes, since the preview returns plain text read from the selected folder.
- Keep an explicit refresh action when confirmation fails and require a second confirmation.
- Use the existing directory checks and additionally reject symbolic links and junctions below the selected export folder on the copy path.

## Risks / Trade-offs

- If the original is not a readable UTF-8 regular file, a copy cannot be offered with a faithful preview.
- A copy is a recovery action for a single transcript. It is not added to a wikilinks index, even if the original export requested one.
