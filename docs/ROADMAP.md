# Product roadmap

## Product direction

Marginalia turns handwritten PDFs into editable Markdown. A PDF may come from a notebook device,
a scanner, or another source. Kindle Scribe exports are tested; exports from other devices have not
been verified. Markdown files can go to any folder. Obsidian vault folders and wikilinks are optional.

## OCR providers

Local OCR runs through Ollama or LM Studio. Claude and Gemini use their public APIs and the user's
API key. The ChatGPT plan preview uses OpenAI's official sign-in flow for local open-source apps and
the public Responses API.

## Future work

Feature ideas and deferred work are listed in [BACKLOG.md](../BACKLOG.md). Device support should follow
tests with representative PDF exports. OCR rendering changes or a Rust extension should follow a
measured Python bottleneck on real handwritten PDFs.
