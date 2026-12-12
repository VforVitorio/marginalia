/**
 * Pure page-state transitions for the Review step's OCR SSE stream (FE-14).
 *
 * Extracted from Review.tsx so the event → state math is unit-testable without a
 * DOM or a live stream. The component keeps the rAF buffering / flush timing;
 * this module only computes the next `pages` array for one event.
 */

import type { SseEvent, StreamPage } from "./sse";

export type OcrStatus = "running" | "stopped" | "done" | "error" | "disconnected";

/** An unfinished page stays read-only until OCR stops or fails. */
export function canEditReviewPage(status: OcrStatus, page: StreamPage): boolean {
  return !page.streaming && (page.done || status === "stopped" || status === "error");
}

/**
 * Reconcile a snapshot or apply a live page update. Locally edited pages keep
 * their current Markdown when a snapshot arrives.
 */
export function applyPageEvent(
  pages: StreamPage[],
  event: SseEvent,
  editedPages?: ReadonlySet<number>,
): StreamPage[] {
  switch (event.type) {
    case "job_snapshot":
    case "job_stopped": {
      if (!editedPages?.size) return event.pages;
      const localMarkdown = new Map(
        pages.filter((page) => editedPages.has(page.index)).map((page) => [page.index, page.markdown]),
      );
      return event.pages.map((page) => ({
        ...page,
        markdown: page.streaming ? page.markdown : (localMarkdown.get(page.index) ?? page.markdown),
      }));
    }
    case "page_started":
      return pages.map((page) =>
        page.index === event.index && !page.done ? { ...page, markdown: "", streaming: true } : page,
      );
    case "page_delta":
      return pages.map((page) =>
        page.index === event.index && !page.done
          ? { ...page, markdown: page.markdown + event.text }
          : page,
      );
    case "page_done":
      return pages.map((page) =>
        page.index === event.index ? { ...page, done: true, streaming: false } : page,
      );
    case "error":
      if (!pages.some((page) => page.streaming)) return pages;
      return pages.map((page) => (page.streaming ? { ...page, streaming: false } : page));
    default:
      return pages;
  }
}

/** Full or partial export can open once the job and its edits have reached a saved state. */
export function canExportReview(
  status: OcrStatus,
  pages: StreamPage[],
  allPagesDone: boolean,
  pendingWork: boolean,
): boolean {
  if (pendingWork) return false;
  if (status === "done") return allPagesDone;
  return status === "stopped" && pages.some((page) => page.done || page.markdown.trim() !== "");
}
