/**
 * Review page transcriptions as OCR runs and save edits before export.
 */

import { memo, useCallback, useLayoutEffect, useState } from "react";
import { CHATGPT_PROVIDER_ID, pageImageUrl, type OcrSelection, type ProviderStatus } from "../api/client";
import { ChatGPTUsageLink } from "../components/ChatGPTPanel";
import type { StreamPage } from "../lib/sse";
import { canEditReviewPage, canExportReview } from "../lib/reviewReducer";
import { ErrorBanner } from "../components/ErrorBanner";
import { MarkdownEditor } from "../components/MarkdownEditor";
import { Spinner } from "../components/Spinner";
import { useReviewJob } from "./useReviewJob";

interface ReviewProps {
  jobId: string;
  jobName: string;
  pageCount: number;
  selection: OcrSelection | null;
  needsProviderAccount: boolean;
  providers: ProviderStatus[] | null;
  selectingProvider: boolean;
  onExport: () => void;
  onExportReadyChange: (ready: boolean) => void;
  onPendingWorkChange: (pending: boolean) => void;
  onBack: () => void;
  onForget: () => void;
}

export function Review({
  jobId,
  jobName,
  pageCount,
  selection,
  needsProviderAccount,
  providers,
  selectingProvider,
  onExport,
  onExportReadyChange,
  onPendingWorkChange,
  onBack,
  onForget,
}: ReviewProps) {
  // activePage is the 1-based page index (not an array position) — look pages up by .index.
  const [activePage, setActivePage] = useState(1);
  const {
    pages, binding, ocrStatus, streamReady, pendingAction, streamError, loadError, initialLoading,
    pageSaves, editPage, retrySave, retryLoad, reconnect, dismissStreamError, stop, resume,
  } = useReviewJob(jobId);

  const active = pages.find((page) => page.index === activePage);
  const activeEditable =
    active !== undefined &&
    canEditReviewPage(ocrStatus, active) &&
    (active.done || pendingAction === null);

  // Keep the editor callback stable when only another page receives OCR text.
  const handleActiveMarkdownChange = useCallback(
    (value: string) => {
      if (activeEditable && active) editPage(active, value);
    },
    [active, activeEditable, editPage],
  );

  const doneCount = pages.filter((p) => p.done).length;
  const progress = pageCount > 0 ? doneCount / pageCount : 0;
  const pendingWork = pendingAction !== null || pageSaves.size > 0;
  const savingEdits = Array.from(pageSaves.values()).some((save) => save.type === "saving");
  const hasInFlightWork = pendingAction !== null || savingEdits;

  const exportReady = canExportReview(ocrStatus, pages, doneCount === pageCount, pendingWork);
  useLayoutEffect(() => {
    onPendingWorkChange(pendingWork);
    return () => onPendingWorkChange(false);
  }, [pendingWork, onPendingWorkChange]);
  useLayoutEffect(() => {
    onExportReadyChange(exportReady);
    return () => onExportReadyChange(false);
  }, [exportReady, onExportReadyChange]);
  const progressText = `${doneCount} / ${pageCount} pages transcribed.`;
  const paused = ocrStatus === "stopped" || ocrStatus === "error";
  const canChooseProvider = paused && Boolean(selection && (
    selection.provider_id !== binding?.provider_id || selection.model !== binding?.model ||
    selection.account_id !== (binding?.account_id ?? null)
  ));
  const statusText = {
    running: `${pendingAction === "stop" ? "Stopping OCR…" : "OCR running…"} ${progressText}`,
    stopped: binding ? `OCR stopped. ${progressText}` : `Choose an OCR provider and model to continue. ${progressText}`,
    done: `OCR complete. ${progressText}`,
    error: "OCR failed. Check the selected provider and model.",
    disconnected: "OCR disconnected. Reconnect to see current progress.",
  }[ocrStatus];
  const hasIncompleteText = pages.some((page) => !page.done && page.markdown.trim() !== "");
  const restartNotice =
    hasIncompleteText && (ocrStatus === "stopped" || ocrStatus === "error")
      ? "Restarting OCR replaces unfinished text."
      : null;
  function selectionLabel(ocr: OcrSelection) {
    const provider = providers?.find(({ id }) => id === ocr.provider_id);
    if (ocr.provider_id !== CHATGPT_PROVIDER_ID) {
      return `${provider?.display_name ?? ocr.provider_id} · ${ocr.model}`;
    }
    const account = provider?.accounts?.find(({ id }) => id === ocr.account_id);
    const model = selection?.account_id === ocr.account_id ? provider?.model_names?.[ocr.model] : undefined;
    return `ChatGPT plan · ${account?.label ?? "Saved account"} · ${model ?? ocr.model}`;
  }

  if (initialLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Spinner size="lg" label="Loading job…" />
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="flex flex-col gap-4">
        <h2 className="font-serif text-lg font-medium text-primary">{jobName}</h2>
        <p className="text-sm text-secondary" role="alert">{loadError}</p>
        <div className="flex flex-wrap gap-2">
          <button className="btn-primary" onClick={retryLoad}>
            Retry load
          </button>
          <button className="btn-secondary" onClick={onBack}>Back to Import</button>
          <button className="btn-secondary" onClick={onForget}>Forget job</button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4 w-full">
      {/* Header row */}
      <div className="flex items-center gap-4 flex-wrap">
        <div className="min-w-0 basis-full sm:flex-1">
          <h2 className="font-serif text-lg font-medium text-primary truncate">{jobName}</h2>
          <p className="text-xs text-muted mt-0.5" role="status">
            {statusText}
            {savingEdits && " Saving edits…"}
            {restartNotice && ` ${restartNotice}`}
          </p>
          {binding && <p className="text-xs text-muted mt-0.5 break-words">{selectionLabel(binding)}</p>}
          {binding?.provider_id === CHATGPT_PROVIDER_ID && (
            <p className="text-xs mt-0.5"><ChatGPTUsageLink /></p>
          )}
        </div>

        {/* Progress bar */}
        <div className="flex items-center gap-2">
          <div
            role="progressbar"
            aria-label="OCR progress"
            aria-valuenow={Math.round(progress * 100)}
            aria-valuemin={0}
            aria-valuemax={100}
            className="w-32 h-1.5 rounded-full bg-surface-2 overflow-hidden"
          >
            <div
              className="h-full rounded-full transition-[width] duration-500"
              style={{
                width: `${progress * 100}%`,
                backgroundColor: "var(--color-accent)",
              }}
            />
          </div>
          <span className="text-2xs text-muted tabular-nums">
            {Math.round(progress * 100)}%
          </span>
        </div>

        {ocrStatus === "running" && (
          <button className="btn-secondary" onClick={stop} disabled={!streamReady || pendingAction !== null}>
            {pendingAction === "stop" ? "Stopping…" : "Stop"}
          </button>
        )}
        {ocrStatus === "stopped" && binding && (
          <button className="btn-secondary" onClick={() => resume()} disabled={pendingWork}>
            {pendingAction === "resume" ? "Resuming…" : "Resume OCR"}
          </button>
        )}
        {ocrStatus === "error" && binding && (
          <button className="btn-secondary" onClick={() => resume()} disabled={pendingWork}>
            {pendingAction === "resume" ? "Retrying…" : "Retry OCR"}
          </button>
        )}
        {ocrStatus === "disconnected" && (
          <button className="btn-secondary" onClick={reconnect} disabled={pendingWork}>
            Reconnect
          </button>
        )}
        <button className="btn-secondary" onClick={onBack} disabled={pendingWork}>
          ← Back
        </button>
        <button className="btn-secondary" onClick={onForget} disabled={hasInFlightWork}>
          Forget job
        </button>
        <button
          className="btn-primary"
          onClick={onExport}
          disabled={!exportReady}
        >
          {ocrStatus === "stopped" ? "Export partial transcript →" : "Export →"}
        </button>
      </div>

      {/* Errors */}
      {streamError && (
        <ErrorBanner message={`OCR error: ${streamError}`} onDismiss={dismissStreamError} />
      )}
      {canChooseProvider && selection && (
        <button
          className="btn-secondary self-start"
          onClick={() => resume(selection)}
          disabled={pendingWork || selectingProvider}
        >
          Continue with {selectionLabel(selection)}
        </button>
      )}
      {paused && needsProviderAccount && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary" disabled>Continue with selected provider</button>
          <p className="text-sm text-secondary">Choose an account in the provider menu to continue.</p>
        </div>
      )}
      {Array.from(pageSaves, ([index, save]) => {
        if (save.type !== "error") return null;
        return (
          <div className="flex items-center justify-between gap-3" key={index} role="alert">
            <p className="text-sm text-secondary">Couldn't save page {index}. {save.message}</p>
            <button className="btn-secondary" onClick={() => retrySave(index)}>
              Retry save
            </button>
          </div>
        );
      })}

      {/* Page tabs */}
      <PageTabs pages={pages} activePage={activePage} onSelect={setActivePage} />

      {/* Main pane: image + editor */}
      {active && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 min-h-[500px]">
          {/* Left — page image */}
          <div className="card p-0 overflow-hidden flex flex-col">
            <div className="px-3 py-2 border-b border-default flex items-center gap-2">
              <span className="text-xs font-medium text-muted uppercase tracking-wide">
                Page {activePage}
              </span>
              <span className="ml-auto">
                {active.streaming && <Spinner size="sm" label="OCR streaming…" />}
                {active.done && !active.streaming && (
                  <DoneChip />
                )}
              </span>
            </div>
            <div className="flex-1 flex items-center justify-center bg-surface overflow-auto p-2">
              <img
                key={`${jobId}-${activePage}`}
                src={pageImageUrl(jobId, activePage)}
                alt={`Page ${activePage} original`}
                className="max-w-full max-h-[70vh] object-contain rounded-lg shadow-warm"
                loading="lazy"
              />
            </div>
          </div>

          {/* Right — markdown editor */}
          <div className="card p-0 flex flex-col">
            <div className="px-3 py-2 border-b border-default flex items-center gap-2">
              <span className="text-xs font-medium text-muted uppercase tracking-wide">
                Transcript
              </span>
              {pageSaves.get(activePage)?.type === "saving" && (
                <span className="text-2xs text-muted ml-auto italic">Saving…</span>
              )}
            </div>
            <MarkdownEditor
              value={active.markdown}
              onChange={handleActiveMarkdownChange}
              streaming={!activeEditable}
              placeholder={
                active.streaming
                  ? "Transcribing…"
                  : active.done
                  ? "Empty page — click to add notes."
                  : ocrStatus === "stopped" || ocrStatus === "error"
                    ? "This page has no transcript yet."
                    : "Waiting for OCR…"
              }
            />
          </div>
        </div>
      )}
    </div>
  );
}

// ── Sub-components ────────────────────────────────────────────────────────────

interface PageTabsProps {
  pages: StreamPage[];
  activePage: number;
  onSelect: (index: number) => void;
}

// Memoised: the tabs only depend on each page's index/done/streaming and the
// active page — NOT the markdown, which changes on every streamed token. The
// custom comparator skips re-rendering all tab buttons while OCR streams text.
const PageTabs = memo(
  function PageTabs({ pages, activePage, onSelect }: PageTabsProps) {
  return (
    <div
      role="tablist"
      aria-label="Pages"
      className="flex gap-1 overflow-x-auto pb-1 scrollbar-thin"
    >
      {pages.map((page) => (
        <button
          key={page.index}
          role="tab"
          aria-selected={page.index === activePage}
          aria-label={`Page ${page.index}${page.done ? " — done" : page.streaming ? " — streaming" : ""}`}
          onClick={() => onSelect(page.index)}
          className={[
            "flex-shrink-0 w-10 h-10 rounded-lg text-xs font-medium transition-colors relative",
            page.index === activePage
              ? "bg-terracotta-500 dark:bg-terracotta-400 text-parchment-50 shadow-warm"
              : "bg-surface-2 text-secondary hover:bg-parchment-200 dark:hover:bg-obsidian-800",
          ].join(" ")}
        >
          {page.index}
          {page.streaming && (
            <span className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-terracotta-400 animate-pulse" />
          )}
          {page.done && !page.streaming && (
            <span className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-green-500/70" />
          )}
        </button>
      ))}
    </div>
  );
  },
  (prev, next) =>
    prev.activePage === next.activePage &&
    prev.onSelect === next.onSelect &&
    prev.pages.length === next.pages.length &&
    prev.pages.every((p, i) => {
      const q = next.pages[i];
      return p.index === q.index && p.done === q.done && p.streaming === q.streaming;
    }),
);

function DoneChip() {
  return (
    <span className="inline-flex items-center gap-1 text-2xs px-1.5 py-0.5 rounded-full bg-green-500/10 text-green-700 dark:text-green-400">
      <svg className="w-2.5 h-2.5" viewBox="0 0 10 10" fill="none">
        <path d="M2 5l2 2 4-4" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      Done
    </span>
  );
}
