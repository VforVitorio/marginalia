<p align="center">
  <img src="docs/logo.svg" alt="" width="160">
</p>

<h1 align="center">Marginalia</h1>

<p align="center"><strong>Turn handwritten PDFs into Markdown.</strong></p>

<p align="center">
  <a href="https://github.com/VforVitorio/marginalia/actions/workflows/ci.yml"><img src="https://github.com/VforVitorio/marginalia/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-yellow.svg" alt="MIT license"></a>
</p>

Marginalia runs OCR on handwritten PDF pages and shows the transcription beside the original. Edits save as you type. Export the reviewed notes as `.md` files to any folder, including an Obsidian vault.

<p align="center">
  <img src="docs/demo/marginalia-demo.gif" alt="A handwritten Kindle Scribe PDF is imported, reviewed, and exported to an Obsidian vault" width="900">
</p>

[Project website](https://vforvitorio.github.io/marginalia/) · [Full demo video](docs/demo/marginalia-demo.mp4) · [Releases](https://github.com/VforVitorio/marginalia/releases)

## Getting started

Install on Windows, macOS, or Linux. The installer needs Git and a shell. It sets up uv and Python, downloads the prebuilt interface, and opens the app at [localhost:8000](http://localhost:8000). Node is only needed when building the frontend from source.

**macOS or Linux**

```bash
curl -fsSL https://raw.githubusercontent.com/VforVitorio/marginalia/main/scripts/install.sh | bash
```

**Windows PowerShell**

```powershell
irm https://raw.githubusercontent.com/VforVitorio/marginalia/main/scripts/install.ps1 | iex
```

Run `uv run marginalia` from the install folder to reopen the app. The default folder is `~/marginalia`.

## From PDF to Markdown

1. **Import.** Drop a PDF into the app or scan a folder of PDFs. Kindle Scribe exports are tested. PDFs from other devices or a scanner may also work when the handwriting is visible on the rendered page. Other devices have yet to be verified on their own exports.
2. **Transcribe and review.** Choose an OCR provider. Edit each transcription while looking at the original page. Fine handwriting and math can still need corrections.
3. **Export.** Enter the absolute path of a destination folder in the field labeled **Destination folder**. Imports from a scanned folder keep their relative folder structure. Turn on wikilinks for linked folder indexes in Obsidian.

The exported files are editable in Markdown or text editors. Callouts, math, Mermaid and wikilinks depend on the editor's renderer. Marginalia previews math with KaTeX.

## OCR providers

| Provider | Setup | Where OCR runs |
| --- | --- | --- |
| Ollama or LM Studio | Install a local runtime and a vision model such as Qwen3-VL | On the machine running the model |
| Claude | Use an Anthropic API key | Anthropic |
| Gemini | Use a Gemini API key | Google |
| ChatGPT plan (preview) | Use **Continue with ChatGPT** in an eligible release and authorize an eligible account | OpenAI |

Local OCR with a runtime on the same machine keeps the page images on that machine. Cloud OCR sends page images to the selected provider. Claude and Gemini use the billing associated with the API key. The ChatGPT preview uses eligible plan usage through [OpenAI's sign-in flow for local open source apps](https://developers.openai.com/siwc/token-sharing-open-source), subject to account availability and usage limits.

To try the ChatGPT preview, open the provider menu, continue with ChatGPT, and grant plan-use permission. Then select the saved account and one of its listed models. OCR jobs keep the account and model selected at import until you explicitly change them in Review. You can check limits or disconnect Marginalia in [ChatGPT usage settings](https://chatgpt.com/settings/usage).

## Development

Clone the repository and copy `providers.example.toml` to `providers.toml`. Run `scripts/run.sh` on macOS or Linux, or `.\scripts\run.ps1` on Windows. The source build needs a Node version supported by the frontend lockfile, such as Node 22.13 or later in the Node 22 series.

For frontend development, run the backend and use `npm run dev` from `frontend/`. Vite serves the development UI on port 5173 and forwards `/api` to port 8000.

The frontend uses React, TypeScript, Tailwind and native browser animations. The backend uses FastAPI and PyMuPDF.

The OCR instructions live in [prompts.py](backend/marginalia/ocr/prompts.py). `SYSTEM_PROMPT` defines the formatting conventions and `HANDWRITING_PROMPT` is the instruction attached to a page. See the [architecture notes](docs/ARCHITECTURE.md) and [repository instructions](AGENTS.md) for development and contributions.

A sample PDF that can be shared publicly is helpful when reporting issues with a new device or export format.

## License

[MIT](LICENSE). Kindle Scribe and Obsidian are trademarks of their respective owners.
