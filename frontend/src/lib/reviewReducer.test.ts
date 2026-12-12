import { describe, expect, it } from "vitest";

import { applyPageEvent, canEditReviewPage, canExportReview } from "./reviewReducer";
import type { StreamPage } from "./sse";

const pages = (): StreamPage[] => [
  { index: 1, markdown: "", done: false, streaming: false },
  { index: 2, markdown: "hello", done: false, streaming: false },
];

describe("applyPageEvent", () => {
  it("page_started marks only its page streaming", () => {
    const next = applyPageEvent(pages(), { type: "page_started", index: 1 });
    expect(next[0].streaming).toBe(true);
    expect(next[1].streaming).toBe(false);
  });

  it("page_delta appends text to its page", () => {
    const next = applyPageEvent(pages(), { type: "page_delta", index: 2, text: " world" });
    expect(next[1].markdown).toBe("hello world");
    expect(next[0].markdown).toBe("");
  });

  it("reconnect replaces the active prefix and preserves edits without duplicating saved text", () => {
    const before: StreamPage[] = [
      { index: 1, markdown: "local edit", done: true, streaming: false },
      { index: 2, markdown: "Hello", done: false, streaming: true },
      { index: 3, markdown: "finished", done: true, streaming: false },
    ];
    const snapshot: StreamPage[] = [
      { index: 1, markdown: "older value", done: true, streaming: false },
      { index: 2, markdown: "Hello world", done: false, streaming: true },
      { index: 3, markdown: "finished", done: true, streaming: false },
    ];
    const caughtUp = applyPageEvent(before, { type: "job_snapshot", pages: snapshot }, new Set([1, 2]));
    const next = applyPageEvent(caughtUp, { type: "page_delta", index: 2, text: "!" });

    expect(next.map((page) => page.markdown)).toEqual(["local edit", "Hello world!", "finished"]);
  });

  it("stop restores the saved incomplete prefix and resuming replaces it", () => {
    const stopped = applyPageEvent(pages(), {
      type: "job_stopped",
      pages: [{ index: 1, markdown: "old prefix", done: false, streaming: false }],
    });
    expect(stopped[0]).toMatchObject({ markdown: "old prefix", done: false, streaming: false });

    const restarted = applyPageEvent(stopped, { type: "page_started", index: 1 });
    const next = applyPageEvent(restarted, { type: "page_delta", index: 1, text: "fresh text" });
    expect(next[0]).toMatchObject({ markdown: "fresh text", done: false, streaming: true });
  });

  it("page_done marks done and clears streaming", () => {
    const streaming = applyPageEvent(pages(), { type: "page_started", index: 1 });
    const next = applyPageEvent(streaming, { type: "page_done", index: 1, markdown: "Persisted transcript" });
    expect(next[0]).toMatchObject({ done: true, streaming: false, markdown: "Persisted transcript" });
  });

  it("keeps the untouched page object referentially stable", () => {
    const before = pages();
    const next = applyPageEvent(before, { type: "page_delta", index: 1, text: "x" });
    expect(next[1]).toBe(before[1]); // page 2 not re-created → memoized pane won't re-render
  });

  it("job_done and errors before any streaming leave pages unchanged", () => {
    const before = pages();
    expect(applyPageEvent(before, { type: "job_done" })).toBe(before);
    expect(applyPageEvent(before, { type: "error", message: "boom", pages: before })).toBe(before);
  });

  it("a provider error unlocks the active page and preserves its visible text", () => {
    const before = pages();
    before[1] = { ...before[1], streaming: true };

    const persisted = [before[0], { ...before[1], markdown: "Earlier saved text", streaming: false }];
    const next = applyPageEvent(before, { type: "error", message: "provider failed", pages: persisted });

    expect(next[0]).toBe(before[0]);
    expect(next[1]).toEqual({ index: 2, markdown: "hello", done: false, streaming: false });
  });

  it("an event for an unknown page index is a no-op on content", () => {
    const before = pages();
    const next = applyPageEvent(before, { type: "page_done", index: 99, markdown: "" });
    expect(next.map((p) => p.done)).toEqual([false, false]);
  });
});

describe("canExportReview", () => {
  it("blocks export while OCR is running or when Stop still has no saved text", () => {
    expect(canExportReview("running", pages(), false, false)).toBe(false);
    expect(canExportReview("stopped", [pages()[0]], false, false)).toBe(false);
  });

  it("blocks partial export until edits finish saving", () => {
    expect(canExportReview("stopped", pages(), false, true)).toBe(false);
    expect(canExportReview("stopped", pages(), false, false)).toBe(true);
  });
});

describe("canEditReviewPage", () => {
  it("keeps a queued page read-only while another page is streaming", () => {
    const [active, queued] = applyPageEvent(pages(), { type: "page_started", index: 1 });
    expect(active.streaming).toBe(true);
    expect(queued.streaming).toBe(false);
    expect(canEditReviewPage("running", queued)).toBe(false);
    expect(canEditReviewPage("disconnected", queued)).toBe(false);
    expect(canEditReviewPage("running", { ...queued, done: true })).toBe(true);
    expect(canEditReviewPage("stopped", queued)).toBe(true);
    expect(canEditReviewPage("error", queued)).toBe(true);
  });
});
