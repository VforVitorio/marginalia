/**
 * Check that reloading a failed job preserves its saved correction until Retry OCR.
 * Usage: node scripts/check-review-error-reload.mjs [frontend-url]
 */

import assert from "node:assert/strict";
import { chromium, expect } from "@playwright/test";

const url = process.argv[2] ?? "http://127.0.0.1:5173";
const job = { jobId: "7b7cc5f460cb4e1ab31a2cc163e9537f", name: "Failed notebook", pageCount: 1 };
const jobUrl = new URL(`/api/jobs/${job.jobId}`, url).href;
const pageUrl = `${jobUrl}/pages/1`;
const correction = "Saved correction after the provider failed.";
const persistedBeforeFailure = "Previously stored incomplete text.";
const visiblePrefix = "A different OCR prefix before failure.";
let markdown = persistedBeforeFailure;
let status = "pending";
let resumeCalls = 0;
let streamCalls = 0;
const receivedEdits = [];

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  await page.addInitScript((activeJob) => {
    localStorage.setItem("marginalia.onboarded", "1");
    localStorage.setItem("marginalia.activeJob", JSON.stringify(activeJob));
  }, job);

  await page.route(jobUrl, (route) =>
    route.fulfill({
      json: {
        job_id: job.jobId,
        name: job.name,
        status,
        provider_id: "fixture",
        model: "fixture-model",
        account_id: null,
        pages: [{ index: 1, markdown, done: false, image_url: `${pageUrl}/image` }],
      },
    }),
  );
  await page.route(`${pageUrl}/image`, (route) => route.fulfill({ status: 204 }));
  await page.route(pageUrl, (route) => {
    const edit = route.request().postDataJSON();
    receivedEdits.push(edit);
    markdown = edit.markdown;
    return route.fulfill({ json: { index: 1, markdown, done: false } });
  });
  await page.route(`${jobUrl}/resume`, (route) => {
    resumeCalls += 1;
    assert.deepEqual(route.request().postDataJSON(), {
      expected_binding: { provider_id: "fixture", model: "fixture-model", account_id: null },
    });
    return route.fulfill({ json: { status: "pending", provider_id: "fixture", model: "fixture-model", account_id: null } });
  });
  await page.route(`${jobUrl}/stream`, (route) => {
    streamCalls += 1;
    const saved = [{ index: 1, markdown, done: false, streaming: false }];
    const events = [{ type: "job_snapshot", pages: saved }, { type: "page_started", index: 1 }];
    if (streamCalls === 1) {
      status = "error";
      events.push(
        { type: "page_delta", index: 1, text: visiblePrefix },
        { type: "error", message: "Provider failed.", pages: saved },
      );
    } else {
      const completed = "Fresh OCR after Retry.";
      events.push(
        { type: "page_delta", index: 1, text: completed },
        { type: "page_done", index: 1, markdown: completed },
        { type: "job_done" },
      );
    }
    return route.fulfill({
      contentType: "text/event-stream",
      body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join(""),
    });
  });

  await page.goto(url, { waitUntil: "domcontentloaded" });
  const retryOcr = page.getByRole("button", { name: "Retry OCR" });
  await expect(retryOcr).toBeEnabled();
  await expect(page.getByText(visiblePrefix, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Edit transcript" }).click();
  await page.getByRole("textbox", { name: "Markdown editor" }).fill(correction);
  await expect.poll(() => markdown).toBe(correction);
  assert.deepEqual(receivedEdits[0], {
    markdown: correction, expected_done: false, expected_text: persistedBeforeFailure,
  });
  await expect(retryOcr).toBeEnabled();

  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(retryOcr).toBeEnabled();
  await expect(page.getByText(correction, { exact: true })).toBeVisible();
  assert.equal(streamCalls, 1);
  assert.equal(resumeCalls, 0);

  await retryOcr.click();
  await expect(page.getByText("Fresh OCR after Retry.", { exact: true })).toBeVisible();
  assert.equal(resumeCalls, 1);
  assert.equal(streamCalls, 2);

  await page.getByRole("button", { name: "Edit transcript" }).click();
  const editor = page.getByRole("textbox", { name: "Markdown editor" });
  const exportButton = page.getByRole("button", { name: "Export →", exact: true });
  await editor.fill("First reviewed version.");
  await expect.poll(() => markdown).toBe("First reviewed version.");
  await expect(exportButton).toBeEnabled();
  await editor.fill("Second reviewed version.");
  await expect.poll(() => markdown).toBe("Second reviewed version.");
  assert.deepEqual(receivedEdits.slice(1), [
    { markdown: "First reviewed version.", expected_done: true, expected_text: "Fresh OCR after Retry." },
    { markdown: "Second reviewed version.", expected_done: true, expected_text: "First reviewed version." },
  ]);
  console.log("Reload preserved the correction, and completed edits sent the last acknowledged text.");
} finally {
  await browser.close();
}
