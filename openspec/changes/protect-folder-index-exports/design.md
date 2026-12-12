# Design

## Context

The structure planner has no vault access. The export service can see the destinations, but it currently writes each plan as it goes and treats any existing index-path file as an index.

## Goals / Non-Goals

The planner describes the folder tree and the export service selects destinations. The write phase starts after the service has checked the full plan. Unmarked indexes and their incoming links receive no automatic migration.

## Decisions

- Check the preferred and suffixed index paths together. Reuse an existing marked index, even if an earlier note blocking the preferred name is gone. For a new index, prefer the existing folder naming convention and use the suffix when the preferred path is occupied.
- Reserve transcript paths before choosing new index paths. If a transcript would take the path of a marked index, the user gets a conflict. Moving an existing index could break links from other notes.
- Store the link list between Markdown comments. Update the list in place and keep all Markdown outside it. A legacy link list has the same format as a hand-written list, so it remains untouched. Transcript re-exports still recognize the existing source and page header.
- Check containment, path collisions, and file ownership before writing. Serialize exports in the app process so concurrent requests see each other's completed index updates. Use the actual chosen path when linking to a child index.

## Risks / Trade-offs

- An unmarked legacy note at the suffixed path can block a new index if the preferred path is occupied. The error identifies the occupied paths so the user can move either note.
- A new managed index begins with links from current exports. Users can copy links from older indexes if those links are still relevant.
- A different program can change the vault during export. New note creation uses exclusive writes and updates replace a single note at a time.

## Migration Plan

Existing notes remain in place. The next wikilinks export into a folder creates its managed index or stops with a conflict if neither candidate can be used.
