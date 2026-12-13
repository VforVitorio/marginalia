# Design

## Context

The project site has English fallback HTML, an English and Spanish translation dictionary, and search and social metadata. The existing demonstration records the Kindle Scribe to Obsidian workflow.

## Goals / Non-Goals

Describe the same input, output, and provider limits on the repository and site. Changes to OCR prompts, authentication, and export behavior belong to their own issues.

## Decisions

- Use handwritten PDF and Markdown as the common labels. Keep the existing demonstration and identify the devices and app it actually shows.
- Describe an ordinary folder as an export destination. Identify wiki links and callouts as features whose rendering depends on the destination.
- Keep provider prerequisites next to the provider list. Link to the official ChatGPT preview documentation and qualify availability by release and account eligibility.
- Update the fallback HTML, both translations, social metadata, and FAQ structured data together.

## Risks / Trade-offs

Other PDF producers may encode handwriting differently. Treat a device as tested only when an actual export from that device has been verified.
