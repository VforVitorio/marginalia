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
let markdown = "Incomplete transcript.";
let resumeCalls = 0;
let streamCalls = 0;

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
        status: "error",
        pages: [{ index: 1, markdown, done: false, image_url: `${pageUrl}/image` }],
      },
    }),
  );
  await page.route(`${pageUrl}/image`, (route) => route.fulfill({ status: 204 }));
  await page.route(pageUrl, (route) => {
    markdown = route.request().postDataJSON().markdown;
    return route.fulfill({ json: { index: 1, markdown, done: false } });
  });
  await page.route(`${jobUrl}/resume`, (route) => {
    resumeCalls += 1;
    return route.fulfill({ json: { status: "pending" } });
  });
  await page.route(`${jobUrl}/stream`, (route) => {
    streamCalls += 1;
    const events = [
      { type: "page_started", index: 1 },
      { type: "page_delta", index: 1, text: "Fresh OCR after Retry." },
      { type: "page_done", index: 1 },
      { type: "job_done" },
    ];
    return route.fulfill({
      contentType: "text/event-stream",
      body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join(""),
    });
  });

  await page.goto(url, { waitUntil: "domcontentloaded" });
  const retryOcr = page.getByRole("button", { name: "Retry OCR" });
  await expect(retryOcr).toBeEnabled();
  await page.getByRole("button", { name: "Edit transcript" }).click();
  await page.getByRole("textbox", { name: "Markdown editor" }).fill(correction);
  await expect.poll(() => markdown).toBe(correction);
  await expect(retryOcr).toBeEnabled();

  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(retryOcr).toBeEnabled();
  await expect(page.getByText(correction, { exact: true })).toBeVisible();
  assert.equal(streamCalls, 0);
  assert.equal(resumeCalls, 0);

  await retryOcr.click();
  await expect(page.getByText("Fresh OCR after Retry.", { exact: true })).toBeVisible();
  assert.equal(resumeCalls, 1);
  assert.equal(streamCalls, 1);
  console.log("Reload preserved the correction and OCR restarted only after Retry OCR.");
} finally {
  await browser.close();
}
