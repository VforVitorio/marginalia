/**
 * Typed API client for marginalia backend.
 *
 * All calls go to /api (Vite dev proxy → :8000; production served directly
 * from FastAPI on :8000). No base-URL config needed.
 *
 * Error contract: the backend returns { "detail": "..." } with the relevant
 * HTTP status. apiFetch throws ApiError on non-2xx responses.
 */

import { readSseStream } from "../lib/sse";

// ── Types ────────────────────────────────────────────────────────────────────

export interface Settings {
  vault_path: string;
  scan_folder: string;
  active_provider: string | null;
  active_model: string | null;
  active_provider_account_id: string | null;
  strategies: string[];
}

export interface ProviderInfo {
  id: string;
  display_name: string;
  kind: "local" | "cloud";
  current_model: string | null;
  models: string[];
}

export interface ProvidersResponse {
  providers: ProviderInfo[];
  active: string | null;
}

export type ProviderState =
  | "ready"
  | "no_model"
  | "unreachable"
  | "needs_key"
  | "invalid_key"
  | "key_store_unavailable"
  | "key_migration_pending"
  | "needs_chatgpt_sign_in"
  | "needs_chatgpt_permission"
  | "chatgpt_ineligible"
  | "chatgpt_usage_limit"
  | "chatgpt_unavailable"
  | "chatgpt_failed"
  | "chatgpt_unsupported"
  | "chatgpt_auth_rejected"
  | "session_changed"
  | "unknown";

export interface ProviderStatus {
  id: string;
  display_name: string;
  kind: "local" | "cloud";
  reachable: boolean;
  models: string[];
  current_model: string | null;
  state: ProviderState;
  hint: string;
  requires_account: boolean;
  accounts?: ChatGPTAccount[];
  model_names?: Record<string, string>;
  plan_notice?: boolean;
}

interface ChatGPTAccount {
  id: string;
  label: string;
  signed_in: boolean;
  plan_enabled: boolean;
}

interface ChatGPTSignInResult {
  status: "pending" | "connected" | "permission_required" | "cancelled" | "expired" | "failed";
  message: string;
  account_id: string | null;
}

export const CHATGPT_PROVIDER_ID = "chatgpt";

export interface ProvidersStatusResponse {
  providers: ProviderStatus[];
  active: string | null;
  active_account_id: string | null;
  settings_readable: boolean;
}

export interface ScannedPdf {
  rel_path: string;
  name: string;
}

export interface ScanResponse {
  pdfs: ScannedPdf[];
}

export interface JobCreated {
  job_id: string;
  name: string;
  pages: number;
}

export interface PageState {
  index: number;
  image_url: string;
  markdown: string;
  done: boolean;
}

export interface JobState {
  job_id: string;
  name: string;
  status: "pending" | "running" | "stopped" | "done" | "error";
  pages: PageState[];
  provider_id: string | null;
  model: string | null;
  account_id: string | null;
}

export interface OcrSelection {
  provider_id: string;
  model: string;
  account_id?: string | null;
}

export interface ExportResult {
  written: string[];
}

export interface SelectProviderRequest {
  provider_id: string;
  model?: string;
  account_id?: string | null;
}

export interface ExportRequest {
  vault_path: string;
  strategies: string[];
  target_dir?: string;
}

export interface ExportConflictPreview {
  path: string;
  copy_path: string;
  existing: string;
  generated: string;
  diff: string | null;
  token: string;
  vault_path: string;
}

// ── Error class ──────────────────────────────────────────────────────────────

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// ── Core fetch helpers ────────────────────────────────────────────────────────

/**
 * Raw fetch layer shared by all three callers.
 *
 * Handles the two error cases every caller would otherwise duplicate:
 *   1. Network failure (fetch rejects)  → ApiError(0, "Cannot reach …")
 *   2. Non-2xx HTTP status              → ApiError(status, detail)
 *
 * The `url` must be the full path (e.g. `/api/jobs`); no prefix is added here.
 * The `init` is forwarded verbatim — callers set their own headers.
 *
 * Returns the raw Response so each caller can read the body in its own way.
 */
async function apiFetchRaw(url: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch {
    throw new ApiError(0, "Cannot reach the backend — is it running?");
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      // ignore parse errors — keep the HTTP status message
    }
    throw new ApiError(response.status, detail);
  }

  return response;
}

/**
 * Typed JSON-returning fetch for standard API calls.
 *
 * Prepends `/api` to `path`, injects `Content-Type: application/json` (callers
 * can override via `init.headers`), and returns the parsed JSON body.
 * Returns `undefined` for 204 No Content responses.
 */
async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  // `...init` first, `headers` last: if `init` carries its own `headers` key,
  // spreading `init` before `headers` lets the merged object win instead of
  // being clobbered by init's raw headers (issue #144 / FE-15).
  const response = await apiFetchRaw(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });

  // 204 No Content → return undefined cast
  if (response.status === 204) return undefined as unknown as T;

  return response.json() as Promise<T>;
}

// ── Settings ─────────────────────────────────────────────────────────────────

export async function getSettings(): Promise<Settings> {
  return apiFetch<Settings>("/settings");
}

export async function updateSettings(partial: Partial<Settings>): Promise<Settings> {
  return apiFetch<Settings>("/settings", {
    method: "PUT",
    body: JSON.stringify(partial),
  });
}

// ── Providers ─────────────────────────────────────────────────────────────────

export async function getProviders(): Promise<ProvidersResponse> {
  return apiFetch<ProvidersResponse>("/providers");
}

export async function selectProvider(req: SelectProviderRequest): Promise<Settings> {
  return apiFetch<Settings>("/providers/select", {
    method: "POST",
    body: JSON.stringify(req),
  });
}

/** Live per-provider status (reachable / models loaded / next step). */
export async function getProvidersStatus(): Promise<ProvidersStatusResponse> {
  return apiFetch<ProvidersStatusResponse>("/providers/status");
}

export function startChatGPTSignIn(accountId?: string, reconsent = false) {
  return apiFetch<{ attempt_id: string; authorization_url: string }>("/providers/chatgpt/sign-in", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, reconsent }),
  });
}

export function getChatGPTSignIn(attemptId: string, cancel = false): Promise<ChatGPTSignInResult> {
  return apiFetch<ChatGPTSignInResult>(`/providers/chatgpt/sign-in/${encodeURIComponent(attemptId)}`, {
    method: cancel ? "DELETE" : "GET",
    cache: "no-store",
  });
}

export function signOutChatGPT(accountId: string) {
  return apiFetch<{ revocation_confirmed: boolean }>(
    `/providers/chatgpt/accounts/${encodeURIComponent(accountId)}/session`,
    { method: "DELETE" },
  );
}

export function acknowledgeChatGPTPlan(): Promise<void> {
  return apiFetch<void>("/providers/chatgpt/plan-notice", { method: "POST" });
}

/** Downloaded models the app can load headless (LM Studio); [] for other providers. */
export async function getLoadableModels(providerId: string): Promise<string[]> {
  return apiFetch<string[]>(`/providers/${providerId}/loadable`);
}

/** Start LM Studio (headless if needed) and load a model. Resolves once loaded (can take ~2 min). */
export async function loadModel(providerId: string, model: string): Promise<ProviderStatus> {
  return apiFetch<ProviderStatus>(`/providers/${providerId}/load`, {
    method: "POST",
    body: JSON.stringify({ model }),
  });
}

/** Save a cloud API key entered in the UI (persisted to settings.json, not providers.toml). */
export async function setProviderKey(providerId: string, apiKey: string): Promise<ProviderStatus> {
  return apiFetch<ProviderStatus>(`/providers/${providerId}/key`, {
    method: "POST",
    body: JSON.stringify({ api_key: apiKey }),
  });
}

/** One frame of the pull SSE stream — same `{ type: ... }` envelope as `SseEvent` (AR-02). */
export type PullEvent =
  | { type: "pull_progress"; status: string; percent: number | null }
  | { type: "error"; message: string };

/**
 * Pull a model via Ollama's streaming pull endpoint.
 *
 * Reads the backend's SSE stream frame by frame (via `readSseStream`) and forwards
 * each `pull_progress` event to `onProgress`, so the caller can render live status/
 * percent instead of a static "Pulling…" (issue #138 / FE-06). Previously this
 * drained the body silently and resolved unconditionally, so a failed pull — a
 * dropped Ollama connection, a bad model name — read as success; now a `{type:
 * "error"}` frame throws an `ApiError` instead (issue #138 / BE-04).
 */
export async function pullModel(
  providerId: string,
  model: string,
  onProgress?: (event: PullEvent) => void,
): Promise<void> {
  const response = await apiFetchRaw(`/api/providers/${providerId}/pull`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model }),
  });

  for await (const event of readSseStream<PullEvent>(response)) {
    onProgress?.(event);
    if (event.type === "error") {
      throw new ApiError(0, event.message);
    }
  }
}

// ── Path suggestions (settings / onboarding inputs) ────────────────────────────

export async function getVaultSuggestions(): Promise<string[]> {
  return apiFetch<string[]>("/paths/vaults");
}

export async function getScanFolderSuggestions(): Promise<string[]> {
  return apiFetch<string[]>("/paths/scan-folders");
}

// ── Scan ─────────────────────────────────────────────────────────────────────

export async function scanFolder(): Promise<ScanResponse> {
  return apiFetch<ScanResponse>("/scan");
}

// ── Jobs ─────────────────────────────────────────────────────────────────────

/**
 * POST /api/jobs as multipart/form-data. Do NOT set Content-Type — fetch sets it
 * with the correct boundary. The backend accepts either a `file` or a `rel_path`
 * form field.
 */
async function postJobForm(form: FormData, selection: OcrSelection | null): Promise<JobCreated> {
  if (selection) {
    form.set("provider_id", selection.provider_id);
    form.set("model", selection.model);
    if (selection.account_id) form.set("account_id", selection.account_id);
  }
  // No Content-Type header — fetch must set it with the multipart boundary.
  const response = await apiFetchRaw("/api/jobs", { method: "POST", body: form });
  return response.json() as Promise<JobCreated>;
}

/** Create a job from a file upload (drag-and-drop / file picker). */
export async function createJobFromFile(file: File, selection: OcrSelection | null): Promise<JobCreated> {
  const form = new FormData();
  form.append("file", file);
  return postJobForm(form, selection);
}

/** Create a job from a scanned PDF (rel_path returned by GET /api/scan). */
export async function createJobFromScan(relPath: string, selection: OcrSelection | null): Promise<JobCreated> {
  const form = new FormData();
  form.append("rel_path", relPath);
  return postJobForm(form, selection);
}

export async function getJob(jobId: string): Promise<JobState> {
  return apiFetch<JobState>(`/jobs/${jobId}`);
}

/** Stop the OCR runner and return the saved progress. */
export async function stopJob(jobId: string): Promise<JobState> {
  return apiFetch<JobState>(`/jobs/${jobId}/stop`, { method: "POST" });
}

/** Allow the stream to restart a stopped or failed OCR job. */
export async function resumeJob(
  jobId: string,
  expectedBinding: OcrSelection | null,
  selection?: OcrSelection,
): Promise<JobState> {
  return apiFetch<JobState>(`/jobs/${jobId}/resume`, {
    method: "POST",
    body: JSON.stringify({ expected_binding: expectedBinding, selection }),
  });
}

export async function updatePageMarkdown(
  jobId: string,
  pageIndex: number,
  markdown: string,
  expectedDone: boolean,
  expectedText: string,
): Promise<void> {
  return apiFetch<void>(`/jobs/${jobId}/pages/${pageIndex}`, {
    method: "PUT",
    body: JSON.stringify({ markdown, expected_done: expectedDone, expected_text: expectedText }),
  });
}

export async function exportJob(
  jobId: string,
  req: ExportRequest,
): Promise<ExportResult> {
  return apiFetch<ExportResult>(`/jobs/${jobId}/export`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function getExportConflict(jobId: string, targetDir?: string): Promise<ExportConflictPreview> {
  return apiFetch<ExportConflictPreview>(`/jobs/${jobId}/export/conflict`, {
    method: "POST",
    body: JSON.stringify({ target_dir: targetDir }),
  });
}

export function exportJobCopy(jobId: string, targetDir: string | undefined, token: string): Promise<ExportResult> {
  return apiFetch<ExportResult>(`/jobs/${jobId}/export/copy`, {
    method: "POST",
    body: JSON.stringify({ target_dir: targetDir, preview_token: token }),
  });
}

/** URL for a page image (used directly in <img src> — not a fetch call). */
export function pageImageUrl(jobId: string, pageIndex: number): string {
  return `/api/jobs/${jobId}/pages/${pageIndex}/image`;
}
