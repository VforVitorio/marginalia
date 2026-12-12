/**
 * Review page transcriptions as OCR runs and save edits before export.
 */

import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ApiError,
  getJob,
  resumeJob,
  stopJob,
  updatePageMarkdown,
  pageImageUrl,
  type PageState,
} from "../api/client";
import type { SseEvent, StreamPage } from "../lib/sse";
import { useJobStream } from "../lib/useJobStream";
import { applyPageEvent, canEditReviewPage, canExportReview, type OcrStatus } from "../lib/reviewReducer";
import { ErrorBanner } from "../components/ErrorBanner";
import { MarkdownEditor } from "../components/MarkdownEditor";
import { Spinner } from "../components/Spinner";

interface ReviewProps {
  jobId: string;
  jobName: string;
  pageCount: number;
  onExport: () => void;
  onExportReadyChange: (ready: boolean) => void;
  onPendingWorkChange: (pending: boolean) => void;
  onBack: () => void;
  onForget: () => void;
}

interface PageEditBase {
  expectedDone: boolean;
  expectedText: string;
}

interface PageEdit {
  markdown: string;
  base: PageEditBase;
}

type SaveStatus = { type: "saving" } | { type: "error"; message: string; edit: PageEdit };

function savedPages(pages: PageState[]): StreamPage[] {
  return pages.map(({ index, markdown, done }) => ({ index, markdown, done, streaming: false }));
}

export function Review({
  jobId,
  jobName,
  pageCount,
  onExport,
  onExportReadyChange,
  onPendingWorkChange,
  onBack,
  onForget,
}: ReviewProps) {
  const [pages, setPages] = useState<StreamPage[]>([]);
  // activePage is the 1-based page index (not an array position) — look pages up by .index.
  const [activePage, setActivePage] = useState(1);
  const [ocrStatus, setOcrStatus] = useState<OcrStatus>("running");
  const [streamReady, setStreamReady] = useState(false);
  const [pendingAction, setPendingAction] = useState<"stop" | "resume" | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [loadAttempt, setLoadAttempt] = useState(0);

  const streamClosed = useRef(false);
  const editedPages = useRef(new Set<number>());
  const editBases = useRef(new Map<number, PageEditBase>());
  const [pageSaves, setPageSaves] = useState(() => new Map<number, SaveStatus>());
  const saveTimers = useRef<Map<number, ReturnType<typeof setTimeout>>>(new Map());
  const pendingSaves = useRef(new Map<number, PageEdit>());
  const saveRequests = useRef(new Map<number, Promise<void>>());

  const rememberPersistedPages = useCallback((persisted: Pick<StreamPage, "index" | "done" | "markdown">[]) => {
    for (const page of persisted) {
      if (!editedPages.current.has(page.index)) {
        editBases.current.set(page.index, { expectedDone: page.done, expectedText: page.markdown });
      }
    }
  }, []);

  // ── Initial state fetch ──────────────────────────────────────────────────

  useEffect(() => {
    let active = true;
    getJob(jobId)
      .then((job) => {
        if (!active) return;
        rememberPersistedPages(job.pages);
        setPages(savedPages(job.pages));
        if (job.status === "done" || job.status === "stopped" || job.status === "error") setOcrStatus(job.status);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setLoadError("This saved job is no longer available.");
        } else {
          setLoadError(err instanceof Error ? err.message : "Couldn't load this job.");
        }
      })
      .finally(() => {
        if (active) setInitialLoading(false);
      });
    return () => {
      active = false;
    };
  }, [jobId, loadAttempt, rememberPersistedPages]);

  // ── SSE stream ───────────────────────────────────────────────────────────

  // page_delta frames arrive one per token, each its own SSE task — React 18
  // can't batch across separate browser tasks, so without buffering, render
  // rate equals token rate. Accumulate delta text per page in a ref and flush
  // to state once per animation frame: many token concatenations collapse
  // into one setPages call, capping re-renders at the display refresh rate.
  const deltaBuffer = useRef<Map<number, string>>(new Map());
  const flushHandle = useRef<number | null>(null);

  const applyDeltaBuffer = useCallback(() => {
    flushHandle.current = null;
    if (deltaBuffer.current.size === 0) return;
    const updates = deltaBuffer.current;
    deltaBuffer.current = new Map();
    setPages((prev) => {
      let next = prev;
      for (const [index, text] of updates) {
        next = applyPageEvent(next, { type: "page_delta", index, text });
      }
      return next;
    });
  }, []);

  // Flush synchronously (cancelling any scheduled frame first) before events
  // that depend on the page's markdown being fully up to date — otherwise a
  // page_done could commit while a token or two is still sitting in the
  // buffer, one frame behind.
  const flushDeltaBufferNow = useCallback(() => {
    if (flushHandle.current !== null) {
      cancelAnimationFrame(flushHandle.current);
    }
    applyDeltaBuffer();
  }, [applyDeltaBuffer]);

  const applySnapshot = useCallback(
    (event: Extract<SseEvent, { type: "job_snapshot" | "job_stopped" }>) => {
      flushDeltaBufferNow();
      for (const page of event.pages) {
        if (page.streaming) {
          editedPages.current.delete(page.index);
          editBases.current.delete(page.index);
        }
      }
      rememberPersistedPages(event.pages.filter((page) => !page.streaming));
      const edits = new Set(editedPages.current);
      setPages((prev) => applyPageEvent(prev, event, edits));
    },
    [flushDeltaBufferNow, rememberPersistedPages],
  );

  const handleSseEvent = useCallback(
    (event: SseEvent) => {
      if (streamClosed.current) return;
      if (event.type === "job_snapshot" || event.type === "job_stopped") {
        applySnapshot(event);
        setStreamReady(true);
        if (event.type === "job_stopped") {
          streamClosed.current = true;
          setOcrStatus("stopped");
        }
      } else if (event.type === "page_started") {
        flushDeltaBufferNow();
        editedPages.current.delete(event.index);
        editBases.current.delete(event.index);
        // Mark the page streaming, but do NOT move the user's view — auto-jumping
        // pages mid-OCR (or while they're editing) is disorienting. They navigate
        // via the tab bar; the dots there show which pages are done.
        setPages((prev) => applyPageEvent(prev, event));
      } else if (event.type === "page_delta") {
        const current = deltaBuffer.current.get(event.index) ?? "";
        deltaBuffer.current.set(event.index, current + event.text);
        if (flushHandle.current === null) {
          flushHandle.current = requestAnimationFrame(applyDeltaBuffer);
        }
      } else if (event.type === "page_done") {
        flushDeltaBufferNow();
        rememberPersistedPages([{ index: event.index, markdown: event.markdown, done: true }]);
        setPages((prev) => applyPageEvent(prev, event));
      } else if (event.type === "job_done") {
        flushDeltaBufferNow();
        streamClosed.current = true;
        setOcrStatus("done");
      } else if (event.type === "error") {
        flushDeltaBufferNow();
        streamClosed.current = true;
        rememberPersistedPages(event.pages);
        const edits = new Set(editedPages.current);
        setPages((prev) => applyPageEvent(prev, event, edits));
        setStreamError(event.message);
        setOcrStatus("error");
      }
    },
    [applyDeltaBuffer, applySnapshot, flushDeltaBufferNow, rememberPersistedPages],
  );

  useJobStream(
    initialLoading || loadError !== null || ocrStatus !== "running" ? null : jobId,
    handleSseEvent,
    undefined,
    () => {
      if (streamClosed.current) return;
      flushDeltaBufferNow();
      streamClosed.current = true;
      setStreamReady(false);
      setOcrStatus("disconnected");
      setStreamError("Connection to the OCR stream was lost.");
    },
  );

  const handleStop = async () => {
    setPendingAction("stop");
    setStreamError(null);
    try {
      const job = await stopJob(jobId);
      streamClosed.current = true;
      applySnapshot({ type: "job_snapshot", pages: savedPages(job.pages) });
      if (job.status === "running" || job.status === "pending") {
        setOcrStatus("disconnected");
        setStreamError("OCR was resumed. Reconnect to see its progress.");
      } else {
        setOcrStatus(job.status);
      }
    } catch (err) {
      setStreamError(err instanceof Error ? err.message : "Couldn't stop OCR.");
    } finally {
      setPendingAction(null);
    }
  };

  const reconnect = () => {
    streamClosed.current = false;
    setStreamError(null);
    setStreamReady(false);
    setOcrStatus("running");
  };

  const restartOcr = () => {
    for (const page of pages) {
      if (!page.done) {
        editedPages.current.delete(page.index);
        editBases.current.delete(page.index);
      }
    }
    reconnect();
  };

  const handleResume = async () => {
    setPendingAction("resume");
    setStreamError(null);
    try {
      await resumeJob(jobId);
      restartOcr();
    } catch (err) {
      setStreamError(err instanceof Error ? err.message : "Couldn't resume OCR.");
    } finally {
      setPendingAction(null);
    }
  };

  // ── Auto-save ────────────────────────────────────────────────────────────
  //
  // scheduleSave/savePage/handleMarkdownChange are wrapped in useCallback so
  // MarkdownEditor's onChange prop (built from handleMarkdownChange below,
  // bound to the active page) stays referentially stable across renders that
  // don't change the active page. Without this, a fresh closure every render
  // would defeat React.memo on MarkdownEditor — the whole point of the memo
  // boundary is skipping re-render/re-parse for a page that hasn't changed.

  const savePage = useCallback(
    (pageIndex: number) => {
      const edit = pendingSaves.current.get(pageIndex);
      if (!edit) return;
      pendingSaves.current.delete(pageIndex);
      saveTimers.current.delete(pageIndex);

      // An older request must finish before this edit can write the same page.
      const previous = saveRequests.current.get(pageIndex) ?? Promise.resolve();
      const request: Promise<void> = previous.then(async () => {
        let failure: SaveStatus | undefined;
        try {
          await updatePageMarkdown(jobId, pageIndex, edit.markdown, edit.base.expectedDone, edit.base.expectedText);
          // A queued edit in this Review session can build on its acknowledged predecessor.
          edit.base.expectedText = edit.markdown;
        } catch (err) {
          failure = { type: "error", message: err instanceof Error ? err.message : "Save failed.", edit };
        }
        if (saveRequests.current.get(pageIndex) !== request) return;
        saveRequests.current.delete(pageIndex);
        if (pendingSaves.current.has(pageIndex)) return;
        setPageSaves((prev) => {
          const statuses = new Map(prev);
          if (failure) statuses.set(pageIndex, failure);
          else statuses.delete(pageIndex);
          return statuses;
        });
      });
      saveRequests.current.set(pageIndex, request);
    },
    [jobId],
  );

  const scheduleSave = useCallback(
    (pageIndex: number, edit: PageEdit) => {
      setPageSaves((prev) => new Map(prev).set(pageIndex, { type: "saving" }));
      const existing = saveTimers.current.get(pageIndex);
      if (existing !== undefined) clearTimeout(existing);
      pendingSaves.current.set(pageIndex, edit);
      const timer = setTimeout(() => savePage(pageIndex), 800);
      saveTimers.current.set(pageIndex, timer);
    },
    [savePage],
  );

  const handleMarkdownChange = useCallback(
    (page: StreamPage, markdown: string) => {
      const base = editBases.current.get(page.index);
      if (!base || base.expectedDone !== page.done) return;
      editedPages.current.add(page.index);
      setPages((prev) =>
        prev.map((item) => (item.index === page.index ? { ...item, markdown } : item)),
      );
      scheduleSave(page.index, { markdown, base });
    },
    [scheduleSave],
  );

  const active = pages.find((page) => page.index === activePage);
  const activeEditable =
    active !== undefined &&
    canEditReviewPage(ocrStatus, active) &&
    (active.done || pendingAction === null);

  // Bound to the active page, so it's a new reference only when the user
  // switches pages — not on every render triggered by streaming elsewhere.
  const handleActiveMarkdownChange = useCallback(
    (value: string) => {
      if (activeEditable && active) handleMarkdownChange(active, value);
    },
    [active, activeEditable, handleMarkdownChange],
  );

  // On unmount, flush any debounced-but-unsaved edit before clearing its timer.
  // Otherwise navigating to Export within the 800 ms window silently drops the
  // last edit. Capture the Map refs now so cleanup closes over the same instances.
  useEffect(() => {
    const timers = saveTimers.current;
    const pending = pendingSaves.current;
    return () => {
      timers.forEach(clearTimeout);
      pending.forEach((_, pageIndex) => savePage(pageIndex));
      // Cancel any scheduled delta-buffer flush — it's display-only state, not
      // a save, so it needs cancelling (not flushing) to avoid a post-unmount
      // setPages call.
      if (flushHandle.current !== null) {
        cancelAnimationFrame(flushHandle.current);
        flushHandle.current = null;
      }
    };
  }, [savePage]);

  // ── Rendering ────────────────────────────────────────────────────────────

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
  const statusText = {
    running: `${pendingAction === "stop" ? "Stopping OCR…" : "OCR running…"} ${progressText}`,
    stopped: `OCR stopped. ${progressText}`,
    done: `OCR complete. ${progressText}`,
    error: "OCR failed. Check the selected provider and model.",
    disconnected: "OCR disconnected. Reconnect to see current progress.",
  }[ocrStatus];
  const hasIncompleteText = pages.some((page) => !page.done && page.markdown.trim() !== "");
  const restartNotice =
    hasIncompleteText && (ocrStatus === "stopped" || ocrStatus === "error")
      ? "Restarting OCR replaces unfinished text."
      : null;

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
          <button
            className="btn-primary"
            onClick={() => {
              setInitialLoading(true);
              setLoadError(null);
              setLoadAttempt((attempt) => attempt + 1);
            }}
          >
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
        <div className="flex-1 min-w-0">
          <h2 className="font-serif text-lg font-medium text-primary truncate">{jobName}</h2>
          <p className="text-xs text-muted mt-0.5" role="status">
            {statusText}
            {savingEdits && " Saving edits…"}
            {restartNotice && ` ${restartNotice}`}
          </p>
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
          <button className="btn-secondary" onClick={handleStop} disabled={!streamReady || pendingAction !== null}>
            {pendingAction === "stop" ? "Stopping…" : "Stop"}
          </button>
        )}
        {ocrStatus === "stopped" && (
          <button className="btn-secondary" onClick={handleResume} disabled={pendingWork}>
            {pendingAction === "resume" ? "Resuming…" : "Resume OCR"}
          </button>
        )}
        {ocrStatus === "error" && (
          <button className="btn-secondary" onClick={handleResume} disabled={pendingWork}>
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
        <ErrorBanner message={`OCR error: ${streamError}`} onDismiss={() => setStreamError(null)} />
      )}
      {Array.from(pageSaves, ([index, save]) => {
        if (save.type !== "error") return null;
        return (
          <div className="flex items-center justify-between gap-3" key={index} role="alert">
            <p className="text-sm text-secondary">Couldn't save page {index}. {save.message}</p>
            <button className="btn-secondary" onClick={() => scheduleSave(index, save.edit)}>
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
