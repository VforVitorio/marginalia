# Marginalia architecture

Architecture decisions, data flow, and module boundaries. For each decision: what is chosen, what is
rejected, and why. Working conventions live in [AGENTS.md](../AGENTS.md); the MVP scope and what's parked,
in [BACKLOG.md](../BACKLOG.md).

## 0. Summary

Marginalia runs locally and turns handwritten PDFs into Markdown. The app scans a folder or accepts
a PDF by drag and drop, streams OCR page by page, and shows each transcript beside the original page
for review. OCR can run through a local model, a provider API key, or the ChatGPT plan preview.
Export writes Markdown files to a chosen folder, including an Obsidian vault, and preserves relative
paths for folder imports.

Kindle Scribe PDF exports are tested. Other handwritten PDFs are potential inputs when the handwriting
is visible on the rendered page. Exports from other devices remain unverified.

## 1. Data flow

```
                        synced folder ────────┐
                          (scan on demand)     │
                                               ▼
  drag & drop PDF ─────────────────────►  ingest/pdf.py ──► [Notebook: pages as PNG]
                                                                   │
                                                                   ▼
                                              jobs/service.py  (orchestrator)
                                                   │  per page:
                                                   │     ocr/<engine>.transcribe_page(png, prompt)
                                                   │     → stream text → persist page_n.md
                                                   ▼
                                          SSE: page_started/page_delta/page_done/job_done
                                                   │
                                                   ▼
                                       frontend Review (image ↔ markdown, editable)
                                                   │  PUT /api/jobs/{id}/pages/{n}
                                                   ▼
                                       export/service.py ──► structure/mapper.py
                                                   │            (mirror + optional wikilinks)
                                                   ▼
                                          Selected folder (.md with frontmatter)
```

A job's live state lives in `data/jobs/{id}/`. The `job.json` file holds page transcriptions, OCR status,
and the selected provider, model, and optional account ID. Each `page_n.png` stores the corresponding
rendered page.

## 2. Seam 1 — `OCREngine` (interchangeable OCR backends)

A `Protocol` with a single work method that **streams** a page's text:

```python
class OCREngine(Protocol):
    info: EngineInfo  # id, display_name, kind=local|cloud, current_model

    def models(self) -> list[str]: ...  # models available on this backend
    async def transcribe_page(self, image_png: bytes, prompt: str) -> AsyncIterator[str]: ...
```

The engine takes **one image and a prompt** and returns **text chunks**. It knows nothing about jobs,
SSE, export destinations, or FastAPI. That ignorance is the boundary that makes it testable and swappable.

**Implementations:**

- **`OpenAICompatEngine`** — one adapter parameterized by `base_url` + `api_key` + `model`, speaking the
  OpenAI-compatible *chat completions* API (`POST {base_url}/chat/completions`, image as a data URL in a
  vision message, `stream=true`, delta parsing). The three backends differ only in those three params:
  - Ollama → `http://localhost:11434/v1`
  - LM Studio → `http://localhost:1234/v1`
  - Gemini → `https://generativelanguage.googleapis.com/v1beta/openai/` + the free-tier API key.
- **`AnthropicEngine`** sends a PNG content block to the public Anthropic Messages API using
  the user's Anthropic API key. It consumes Claude's text events and requires a successful
  `message_stop` before completing a page.
- **`ChatGPTEngine`** sends a page image to the public Responses API with the access token from
  Sign in with ChatGPT. The loopback OAuth callback validates the registration and identity; account
  tokens are encrypted in the local account vault. Requests use `store=false` and `stream=true`, and
  the engine completes a page only after `response.completed`.

The job runner keeps PDF rendering and persistence outside the adapters. All adapters stream
individual pages through the same job lifecycle.


## 3. Seam 2 — `StructureMapper` (Markdown export paths)

The pure `build_plan` function takes note sources and export strategies and returns plans with paths relative to
the destination folder. The export service writes the planned files under that folder.

- **`mirror`**: always plans one transcript per imported PDF at `<destination> / <relative folder> / <PDF stem>.md`.
  The exporter checks the source header and a SHA-256 fingerprint before replacing a transcript.
  An edited transcript or a legacy export without a fingerprint causes a conflict and stays in place.
- **`wikilinks`**: is optional and creates Obsidian-style index notes in non-root folders with links to child indexes and transcripts.
  The exporter prefers `<folder>.md` and uses `<folder> (index).md` when the preferred path is occupied.
  Later exports reuse the marked index and add links to its managed block. A transcript marker keeps
  the note out of index selection even if its frontmatter changes. Markers in fenced code and HTML
  `<pre>` blocks are ignored. Symbolic links at either filename count as occupied.
  Export reports a conflict before writing if a transcript destination is blocked or neither index
  path can be used.

A folder import gets its relative path from the PDF's location beneath the scan root. For a loose PDF,
the upload contributes only the filename. The export can use the subfolder chosen in the export dialog
or write at the destination root. The mapper uses these filesystem paths.

**Rejected:** all 4 strategies at once (the brief forbids it in the MVP; `tags`/`dataview` stay in the
backlog behind the same contract). One note per page (multiplies files, breaks the "one notebook = one
note" mental unit).

## 4. FastAPI backend + streaming

The app streams OCR events from `GET /api/jobs/{id}/stream`. A reconnect joins the active runner, or
starts a new run with the provider and model saved during import. The importing tab sends the provider,
model, and optional account ID shown in its header as multipart fields on `POST /api/jobs`. If it shows
no selection, the job starts paused. Pages are saved as they complete.

`POST /api/jobs/{id}/resume` requires `expected_binding` with the selection displayed in Review,
or `null` for an unbound job. An optional `selection` with `provider_id`, `model`, and
`account_id` can replace that binding on a stopped or failed job. A stale expected binding returns
HTTP 409. An unfinished job from an earlier release pauses until a selection is confirmed in Review.

**SSE not WebSocket:** the flow is one-way server→client; SSE is simpler, auto-reconnects, and rides plain
HTTP. **Native `StreamingResponse` not `sse-starlette`:** it covers the case in ~10 lines; add
`sse-starlette` only if heartbeats/reconnect fall short.

## 5. Frontend — one interface, one flow

A SPA with a single `Import → Review → Export` flow. The Web Animations API handles step transitions. Provider/model
selection and model management (incl. `ollama pull`) in a header panel, all by buttons. No nested routes,
no scattered panels. **Rejected:** a multi-page router (the product is linear).

## 6. Persistence — on-disk workspace, no database

The job record stores provider, model, and optional account identifiers. The operating system credential
store holds provider credentials and the key for the encrypted ChatGPT account vault at
`data/chatgpt/accounts.enc`. Settings in `data/settings.json` control future imports. Existing jobs keep
their own selection when settings change.

The app runs as one local Uvicorn process. Vault writes, refreshes, and active request tracking use
in-memory locks in that process; they do not coordinate separate Marginalia processes.

**No DB:** the MVP is a short, single-user, local process; files survive restarts, are inspectable, and
`job.json` is trivial. SQLite would be infrastructure for cross-job queries the MVP doesn't make.
**Rejected:** SQLite/Postgres (YAGNI), in-memory-only state (lost on a restart mid-review).

## 7. Configuration

`providers.toml` defines the provider catalogue. It is ignored by Git and can hold manually configured API
keys when the operating system credential store is unavailable. The UI saves new keys in Windows
Credential Manager, macOS Keychain, or Linux Secret Service. Each Marginalia installation uses its own
credential namespace. An existing UI key takes precedence over a key in `providers.toml`.
`data/settings.json` holds the export destination (`vault_path`), active provider, model and account,
and export strategies. ChatGPT registrations use the public OAuth client documented for local
open-source applications. The app keeps the callback on loopback and stores access, refresh, and
identity tokens in the encrypted account vault. On upgrade, legacy UI keys move into the operating
system store on startup. If migration is blocked, the original keys remain on disk and the affected
provider explains how to retry the migration. The settings API never returns them. Unreadable or
invalid settings return defaults on reads and block writes with HTTP 409. Repair the file or back it
up and move it aside before saving new settings.

## 8. Serving model

- **Dev:** Vite `:5173`, proxy `/api` → FastAPI `:8000`.
- **Daily/prod:** FastAPI serves `frontend/dist` **and** the API on `:8000` (one process, one URL).

## 9. Ingest — scan on demand (MVP)

A "Scan folder" button lists the PDFs in the configured folder (recursive, preserving relative path) +
drag & drop of loose PDFs. **No background watcher** in the MVP: live watching adds threading/debounce/
background state for a flow where the import is triggered by hand anyway. The background watcher is in
[BACKLOG.md](../BACKLOG.md).

## 10. File tree (responsibility per module)

```
backend/marginalia/
├── chatgpt_accounts.py  # encrypted ChatGPT account vault and session refresh
├── chatgpt_oauth.py     # loopback Sign in with ChatGPT callback and validation
├── config.py            # settings, provider catalogue, and key migration
├── credentials.py       # access the user's operating system credential store
├── ingest/
│   ├── pdf.py           # PyMuPDF: PDF → per-page PNGs; Notebook/Page models
│   └── scan.py          # list PDFs under the root folder, preserving relative path
├── ocr/
│   ├── engine.py        # OCREngine Protocol + EngineInfo dataclass  (SEAM)
│   ├── openai_compat.py # OpenAICompatEngine (Ollama / LM Studio / Gemini)
│   ├── anthropic.py    # Claude image OCR via Anthropic Messages
│   ├── chatgpt.py      # ChatGPT plan OCR via public Responses API
│   ├── registry.py      # build the active engine from settings; list providers
│   └── prompts.py       # handwriting-OCR prompt(s)
├── models_admin.py      # list/pull/load models via the Ollama & LM Studio HTTP APIs
├── jobs/
│   ├── store.py         # on-disk workspace: job.json, PNGs, MDs  (single source of state)
│   └── service.py       # orchestrate ingest→OCR per page; emit SSE events; persist
├── structure/
│   ├── mapper.py        # StructureMapper: (sources, strategies) → NotePlan[]
│   └── strategies.py    # mirror, wikilinks (combinable)
├── export/
│   ├── service.py       # render with Jinja2 and write Markdown
│   └── templates/note.md.j2
└── api/
    ├── main.py          # FastAPI app; mount routers; serve frontend/dist in prod
    ├── chatgpt.py       # loopback-only ChatGPT account routes
    ├── deps.py          # DI: get_settings, get_engine, get_job_store
    ├── jobs.py          # POST /jobs, GET /jobs/{id}/stream (SSE), PUT pages, POST export
    ├── providers.py     # GET/POST providers; model-admin endpoints
    └── schemas.py       # Pydantic request/response models
```

**Boundaries (what each must NOT know):**
- `ocr/` knows nothing about jobs, SSE, export destinations, or FastAPI. Image → text.
- `structure/` knows nothing about OCR, HTTP, or engines. Pure function.
- `ingest/` knows nothing about OCR or export destinations. PDF → images / list of paths.
- `jobs/service.py` is the **only** place wiring ingest + ocr + persistence and emitting SSE.
- `export/` only knows `structure/`, Markdown file writes, and Jinja2.
- `api/` is thin: routers delegate, no business logic.
- `frontend/` talks only to `/api`.

## 11. Risks and mitigations

1. **Claude API access** requires an Anthropic API key and a model available to its workspace. The
   model probe checks access without transcribing a page. Uploading a page can consume API credits
   through the user's Anthropic account.
2. **ChatGPT plan access** depends on account eligibility and plan limits. The preview uses the
   account's shared plan usage through the public Responses API. The provider menu links to usage settings.
3. **Handwriting OCR quality** — hard handwriting or small local models transcribe poorly. *Mitigation:*
   the review UI is the safety net (edit before export) + a per-page "re-OCR in the cloud" button + a tuned
   prompt + high-DPI rendering.
4. **8 GB VRAM / local model availability** — the Qwen3-VL tag may not exist on Ollama or may not fit.
   *Mitigation:* verify the real tag at scaffold time; default to the 2B/4B that fits; LM Studio as an
   alternate runtime; cloud as a fallback; list whatever the runtime reports (`/api/tags`), don't hardcode.
5. **SSE drop on long pages** — the connection drops mid-OCR. *Mitigation:* persist each page on completion
   (resume from disk) + a periodic heartbeat.
