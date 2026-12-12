# Design

## Context

The export service checks both index filenames before writing. Its existing link block parser can recognize markers in transcript content. Legacy transcripts have a source and page count header followed by one generated section per page.

## Decisions

- Place the transcript marker after the frontmatter and before the first page. Require the same source when replacing a marked transcript. For an unmarked transcript, also check the ordered page headings and their generated spacing.
- Check for a transcript header before looking for an index block. An index block must start outside fenced code. Preserve the existing index delimiters so marked indexes can still be updated in place.
- Resolve each destination's parent before checking the filename. A symbolic link at either index filename can then be skipped regardless of its target. An error resolving the vault path or a required directory is an export conflict. The vault containment check still runs before inspecting any candidate.

## Risks / Trade-offs

A note with the exact legacy transcript structure can be indistinguishable from an old export. The generated marker provides ownership information on subsequent exports.

## Migration Plan

A successful re-export adds the marker to a recognized legacy transcript. Existing folder indexes keep their marker format and file paths.
