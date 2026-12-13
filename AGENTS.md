# marginalia repository instructions

This file is the source of truth for working in this repository. Follow the global operating agreement supplied by the active coding environment and the project-specific rules below.

## 1. Project overview

Marginalia is a local app that turns handwritten PDFs into Markdown. It imports PDFs from a scanned folder or by drag and drop, transcribes pages with local or cloud OCR, and shows each page beside its editable transcript. Export writes Markdown files to a chosen folder and mirrors relative paths for folder imports. An Obsidian vault can be used as the destination, with optional wikilinks. Kindle Scribe PDF exports are tested. Other handwritten PDFs are potential inputs, and exports from other devices remain unverified.

## 2. Tech stack

| Concern | Tool |
|---|---|
| Web framework | FastAPI and Uvicorn |
| Validation | Pydantic v2 |
| Package management | uv |
| Lint and format | Ruff, 120-character line length |
| Types | mypy on `backend/marginalia` |
| Backend tests | pytest and pytest-asyncio |
| PDF rendering | PyMuPDF |
| Local OCR | Qwen3-VL through Ollama or LM Studio |
| Cloud OCR | Anthropic Messages, Gemini API, and ChatGPT plan via the public Responses API (preview) |
| Export | Jinja2 templates |
| Frontend | Vite, React, TypeScript, Tailwind, Web Animations API |
| Streaming | FastAPI `StreamingResponse` with SSE |

## 3. Project structure

```text
backend/marginalia/
  api/          FastAPI routes and request/response schemas
  export/       Markdown rendering and destination writes
  ingest/       PDF rendering and scan-folder enumeration
  jobs/         On-disk job state and OCR runner
  ocr/          OCR provider adapters and registry
  structure/    Pure planning for Markdown export
frontend/src/
  api/          Typed API client
  components/   Shared UI components
  lib/          SSE handling and state reducers
  steps/        Import, Review, and Export flow
```

See `docs/ARCHITECTURE.md` for data flow and module boundaries.

## 4. Git workflow

- `dev` is the integration branch. Each issue uses one short-lived branch from `dev` and one pull request back to `dev`.
- Branches use `fix/<issue>-<slug>`, `feat/<issue>-<slug>`, `docs/<issue>-<slug>`, or `chore/<issue>-<slug>`.
- Reviewed batches move from `dev` to `main` through grouped pull requests. Never commit directly to `main` or bypass branch protection.
- Do not squash merge. Release Please uses individual Conventional Commit history.
- After an issue PR is merged and no active worktree needs it, delete the short-lived branch locally and from origin. Keep `dev` and `main`.
- Use imperative English Conventional Commits such as `fix(export): preserve existing notes`.
- Do not add AI, model, or co-author attribution to commits, pull requests, issues, or release notes.
- Required checks are `test`, `lint`, `typecheck`, and `frontend-build`. All must pass before merging. Security scans remain advisory unless branch protection changes.
- Open an issue for each non-trivial bug or feature. Each issue gets its own branch and pull request to `dev`.

## 5. OpenSpec workflow

- Use OpenSpec for each non-trivial behavior change. The repository uses the `core` profile, `spec-driven` schema, and English artifacts.
- Keep one OpenSpec change scoped to one issue branch. Include a proposal, requirements, design, and tasks when behavior changes.
- For tooling or documentation-only changes with no behavior requirement, set `skip_specs: true` and explain why.
- Validate the change before opening the pull request. Update task checkboxes as implementation and verification complete.
- Archive completed OpenSpec changes in the grouped release flow after the change reaches `main`.

## 6. Commands

Backend from the repository root:

```powershell
uv sync --frozen
uv run uvicorn marginalia.api.main:app --reload
uv run pytest -q
uv run mypy backend/marginalia
uvx ruff check .
uvx ruff format --check .
```

Frontend from `frontend/`:

```powershell
npm ci
npm run dev
npm run lint
npm run test -- --run
npm run build
```

The Vite development server uses port 5173 and proxies `/api` to FastAPI on port 8000. In the installed app, FastAPI serves the built frontend and API on one local port.

## 7. API and frontend contract

- API routes use the `/api` prefix and errors use `{ "detail": "..." }` with the appropriate HTTP status.
- `frontend/src/api/client.ts` mirrors Pydantic schemas in `backend/marginalia/api/schemas.py`. Update both sides in the same issue branch when a request or response changes.
- Wire-format fields remain `snake_case`; local frontend identifiers use `camelCase`.
- OCR events use SSE at `GET /api/jobs/{id}/stream`. Keep event types and payloads aligned across `backend/marginalia/jobs`, `backend/marginalia/api/sse.py`, and `frontend/src/lib/sse.ts`.
- OCR engines know nothing about FastAPI, job storage, SSE, or the export destination. The structure mapper remains pure. Routers delegate business logic to backend services.

## 8. Code quality and safety

- Keep functions small and single-purpose. Prefer explicit names, simple control flow, and existing standard-library or platform features.
- Preserve user-edited Markdown files. Export conflicts must be detected before writes, and path traversal must remain blocked.
- Treat a provider error or incomplete stream as a failed page. Do not mark partial OCR complete.
- Keep blocking PDF rendering off the event loop. Preserve one-process local operation unless a measured need justifies more infrastructure.
- Use tests for behavior changes and verify the actual execution path, not only helper assertions.

## 9. Workflow rules

- Long-running OCR, dependency installation, and builds should not block all other work. Start them, inspect another independent task, then check their result.
- Poll running work and act on new evidence. Do not wait passively when independent review or validation is available.
- Keep each issue branch focused. Merge related issue PRs into `dev` separately, then validate the integration before opening the grouped PR to `main`.

## 10. Tooling notes

- Use uv for Python environment and lockfile changes. Keep `pyproject.toml` and `uv.lock` consistent.
- `data/` and `providers.toml` are local and gitignored. `providers.example.toml` is committed.
- Check the project Playwright script before adding browser tooling. For frontend behavior changes, inspect the rendered app and browser console.
- Consult `docs/research/` as historical audit material and verify every finding against current code before acting on it.

## 11. Lessons learned

<!-- add new entries above this line -->

## 12. Related documents

- `README.md` for the user-facing product overview.
- `docs/ARCHITECTURE.md` for architecture and data flow.
- `docs/ROADMAP.md` for current product work.
- `BACKLOG.md` for deferred product ideas.
- `providers.example.toml` for the provider configuration template.
