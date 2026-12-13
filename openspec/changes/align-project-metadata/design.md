# Design

## Context

The project documentation distinguishes a local application from the local or cloud providers that perform OCR. Its architecture also separates PDF rasterization, export planning, and Markdown writes.

## Decisions

- Use handwritten PDF and Markdown in the package description and project summary. Describe Kindle Scribe as the tested input source and an Obsidian vault as a possible output folder.
- Explain path mirroring using the actual scan root and destination root. Keep configuration and API identifiers such as `vault_path` where they describe the public contract.
- Use Destination folder and PDF folder for the form copy. Keep the Kindle Scribe instructions as a tested example. Update the browser check's button selector to match the new text.

## Risks / Trade-offs

Other devices may export PDFs that render handwriting differently. Device support claims require real sample exports.
