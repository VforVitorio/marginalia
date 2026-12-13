import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getJob, resumeJob, stopJob, type JobState, type OcrSelection, type PageState } from "../api/client";
import { applyPageEvent, type OcrStatus } from "../lib/reviewReducer";
import type { SseEvent, StreamPage } from "../lib/sse";
import { useJobStream } from "../lib/useJobStream";
import { useReviewPageSaves } from "./useReviewPageSaves";

function savedPages(pages: PageState[]): StreamPage[] {
  return pages.map(({ index, markdown, done }) => ({ index, markdown, done, streaming: false }));
}

function savedSelection({ provider_id, model, account_id }: JobState): OcrSelection | null {
  return provider_id && model ? { provider_id, model, account_id } : null;
}

/** Restore a review job and keep its pages in sync with the OCR runner. */
export function useReviewJob(jobId: string) {
  const [pages, setPages] = useState<StreamPage[]>([]);
  const [binding, setBinding] = useState<OcrSelection | null>(null);
  const [ocrStatus, setOcrStatus] = useState<OcrStatus>("running");
  const [streamReady, setStreamReady] = useState(false);
  const [pendingAction, setPendingAction] = useState<"stop" | "resume" | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [loadAttempt, setLoadAttempt] = useState(0);

  const streamClosed = useRef(false);
  const { pageSaves, editPage, retrySave, rememberPersistedPages, clearEditBase, snapshotEditedPages } =
    useReviewPageSaves(jobId, setPages);

  useEffect(() => {
    let active = true;
    getJob(jobId)
      .then((job) => {
        if (!active) return;
        rememberPersistedPages(job.pages);
        setPages(savedPages(job.pages));
        setBinding(savedSelection(job));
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

  function retryLoad() {
    setInitialLoading(true);
    setLoadError(null);
    setLoadAttempt((attempt) => attempt + 1);
  }

  // Batch token deltas per page and paint at most once per animation frame.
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

  // Apply the buffered text before a snapshot or page status update.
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
          clearEditBase(page.index);
        }
      }
      rememberPersistedPages(event.pages.filter((page) => !page.streaming));
      const edits = snapshotEditedPages();
      setPages((prev) => applyPageEvent(prev, event, edits));
    },
    [clearEditBase, flushDeltaBufferNow, rememberPersistedPages, snapshotEditedPages],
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
          if (event.message) setStreamError(event.message);
        }
      } else if (event.type === "page_started") {
        flushDeltaBufferNow();
        clearEditBase(event.index);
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
        const edits = snapshotEditedPages();
        setPages((prev) => applyPageEvent(prev, event, edits));
        setStreamError(event.message);
        setOcrStatus("error");
      }
    },
    [applyDeltaBuffer, applySnapshot, clearEditBase, flushDeltaBufferNow, rememberPersistedPages, snapshotEditedPages],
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
      setBinding(savedSelection(job));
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
        clearEditBase(page.index);
      }
    }
    reconnect();
  };

  const handleResume = async (selection?: OcrSelection) => {
    setPendingAction("resume");
    setStreamError(null);
    try {
      const job = await resumeJob(jobId, binding, selection);
      setBinding(savedSelection(job));
      if (job.status === "done") {
        applySnapshot({ type: "job_snapshot", pages: savedPages(job.pages) });
        setOcrStatus("done");
      } else {
        restartOcr();
      }
    } catch (err) {
      setStreamError(err instanceof Error ? err.message : "Couldn't resume OCR.");
      if (err instanceof ApiError && err.status === 409) {
        try {
          const current = await getJob(jobId);
          setBinding(savedSelection(current));
          applySnapshot({ type: "job_snapshot", pages: savedPages(current.pages) });
          setOcrStatus(current.status === "pending" || current.status === "running" ? "disconnected" : current.status);
        } catch {
          setLoadError("Couldn't refresh this job. Reload it before resuming OCR.");
        }
      }
    } finally {
      setPendingAction(null);
    }
  };

  useEffect(() => {
    return () => {
      if (flushHandle.current !== null) {
        cancelAnimationFrame(flushHandle.current);
        flushHandle.current = null;
      }
    };
  }, [jobId]);

  return {
    pages, binding, ocrStatus, streamReady, pendingAction, streamError, loadError, initialLoading,
    pageSaves, editPage, retrySave, retryLoad, reconnect,
    dismissStreamError: () => setStreamError(null),
    stop: handleStop,
    resume: handleResume,
  };
}
