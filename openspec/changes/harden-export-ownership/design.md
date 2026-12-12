# Design

## Context

The export service checks both index filenames before writing. A transcript header records the source and page count. Both fields can survive edits in Obsidian.

## Decisions

- Place the fingerprint after the frontmatter. Compute SHA-256 over the full UTF-8 export with the digest field empty. Before replacing a transcript, check the source and recompute the fingerprint from the existing bytes without normalizing newlines or stripping a BOM.
- Exclude notes with a transcript header or an unquoted transcript marker from index selection. Ignore markers inside fenced code and HTML `<pre>` blocks, including tags nested in other HTML elements or split across lines. Skip an initial UTF-8 BOM while scanning and retain it when replacing links in a managed block.
- Resolve each destination's parent before checking the filename. A symbolic link at either index filename can then be skipped regardless of its target. An error resolving the vault path or a required directory is an export conflict. The vault containment check still runs before inspecting any candidate.

## Risks / Trade-offs

A change to line endings or an added BOM invalidates the transcript fingerprint. The file stays in the vault as written by the editor.

## Migration Plan

Legacy transcripts and transcripts with a plain ownership marker have no fingerprint. Re-exporting to those paths returns a conflict. Existing folder indexes keep their marker format and file paths.
