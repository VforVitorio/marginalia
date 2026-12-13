/**
 * Exercise Review navigation and export against Vite and an isolated FastAPI server.
 * Usage: node scripts/check-review-save-navigation.mjs [frontend-url] [screenshot-path]
 */

import assert from "node:assert/strict";
import { mkdtemp, readFile, realpath, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { chromium, expect } from "@playwright/test";

const url = process.argv[2] ?? "http://127.0.0.1:5173";
const screenshotPath = process.argv[3];
const originalMarkdown = "Original transcript.";
const editedMarkdown = "Saved transcript after retrying the delayed PUT.";

// The API renders the fixture like any other imported PDF.
function blankPdf() {
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>",
  ];
  let pdf = "%PDF-1.4\n";
  const offsets = [];
  objects.forEach((object, index) => {
    offsets.push(pdf.length);
    pdf += `${index + 1} 0 obj\n${object}\nendobj\n`;
  });
  const xref = pdf.length;
  pdf += "xref\n0 4\n0000000000 65535 f \n";
  for (const offset of offsets) {
    pdf += `${String(offset).padStart(10, "0")} 00000 n \n`;
  }
  return Buffer.from(`${pdf}trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`, "ascii");
}

const vaultParent = await realpath(tmpdir());
const vault = await mkdtemp(join(vaultParent, "marginalia-review-test-"));
assert.equal(dirname(resolve(vault)), vaultParent);
let releasePut;
const putGate = new Promise((resolvePut) => {
  releasePut = resolvePut;
});

const browser = await chromium.launch();
try {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  const page = await context.newPage();
  const consoleErrors = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      consoleErrors.push({ text: message.text(), url: message.location().url });
    }
  });
  page.on("pageerror", (error) => consoleErrors.push({ text: error.message, url: "" }));

  const providerResponse = await page.request.get(new URL("/api/providers/status", url).href);
  assert.ok(providerResponse.ok(), await providerResponse.text());
  const { providers } = await providerResponse.json();
  const fixture = providers.find((provider) => provider.kind === "local" && provider.current_model);
  assert.ok(fixture, "Configure a local fixture provider with a default model.");
  const create = await page.request.post(new URL("/api/jobs", url).href, {
    multipart: {
      file: { name: "review-navigation.pdf", mimeType: "application/pdf", buffer: blankPdf() },
      provider_id: fixture.id,
      model: fixture.current_model,
    },
  });
  assert.ok(create.ok(), await create.text());
  const created = await create.json();
  const job = { jobId: created.job_id, name: created.name, pageCount: created.pages };
  const jobUrl = new URL(`/api/jobs/${job.jobId}`, url).href;
  const pageUrl = `${jobUrl}/pages/1`;
  const stopped = await page.request.post(`${jobUrl}/stop`);
  assert.ok(stopped.ok(), await stopped.text());
  assert.equal((await stopped.json()).status, "stopped");
  const seed = await page.request.put(pageUrl, {
    data: { markdown: originalMarkdown, expected_done: false, expected_text: "" },
  });
  assert.ok(seed.ok(), await seed.text());

  await context.addInitScript((activeJob) => {
    localStorage.setItem("marginalia.onboarded", "1");
    localStorage.setItem("marginalia.activeJob", JSON.stringify(activeJob));
  }, job);
  let putAttempts = 0;
  await page.route(pageUrl, async (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    const edit = route.request().postDataJSON();
    assert.equal(edit.expected_done, false);
    assert.equal(edit.expected_text, originalMarkdown);
    putAttempts += 1;
    if (putAttempts !== 1) return route.continue();
    await putGate;
    return route.fulfill({ status: 503, json: { detail: "Test save failure." } });
  });

  await page.goto(url, { waitUntil: "domcontentloaded" });
  const progress = page.getByRole("navigation", { name: "Progress" });
  const back = page.getByRole("button", { name: "← Back", exact: true });
  const stepImport = progress.getByRole("button", { name: "Go to Import" });
  const stepExport = progress.getByRole("button", { name: "Go to Export" });
  const exportButton = page.getByRole("button", { name: "Export partial transcript →", exact: true });
  await expect(page.getByText(originalMarkdown, { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Resume OCR" })).toBeVisible();
  await expect(page.getByText(/Restarting OCR replaces unfinished text\./)).toBeVisible();
  if (screenshotPath) await page.screenshot({ path: screenshotPath, fullPage: true });
  await expect(back).toBeEnabled();
  await expect(stepImport).toBeVisible();
  const staleTab = await context.newPage();
  await staleTab.goto(url, { waitUntil: "domcontentloaded" });
  await expect(staleTab.getByText(originalMarkdown, { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Edit transcript" }).click();
  await page.getByRole("textbox", { name: "Markdown editor" }).fill(editedMarkdown);
  await expect.poll(() => putAttempts).toBe(1);
  await expect(back).toBeDisabled();
  await back.evaluate((button) => button.click());
  await expect(stepImport).toHaveCount(0);
  await progress.getByText("Import", { exact: true }).click();
  await expect(page.getByRole("heading", { name: job.name })).toBeVisible();
  await expect(exportButton).toBeDisabled();
  await expect(stepExport).toHaveCount(0);
  const whileSaving = await page.request.get(jobUrl);
  assert.equal((await whileSaving.json()).pages[0].markdown, originalMarkdown);

  releasePut();
  const retrySave = page.getByRole("button", { name: "Retry save" });
  await expect(retrySave).toBeVisible();
  await expect(back).toBeDisabled();
  await expect(stepImport).toHaveCount(0);
  await expect(exportButton).toBeDisabled();
  await expect(page.getByRole("button", { name: "Forget job" })).toBeEnabled();
  await retrySave.click();
  await expect(back).toBeEnabled();
  await expect(stepImport).toBeVisible();
  await expect(stepExport).toBeVisible();

  const staleMarkdown = "Obsolete draft in another stopped tab.";
  await staleTab.getByRole("button", { name: "Edit transcript" }).click();
  const stalePut = staleTab.waitForResponse(pageUrl);
  const staleEditor = staleTab.getByRole("textbox", { name: "Markdown editor" });
  await staleEditor.fill(staleMarkdown);
  assert.equal((await stalePut).status(), 409);
  await expect(staleTab.getByText(/Saved text changed/)).toBeVisible();
  await expect(staleEditor).toHaveValue(staleMarkdown);
  await staleTab.close();

  await back.click();
  await progress.getByRole("button", { name: "Go to Review" }).click();
  await expect(page.getByText(editedMarkdown, { exact: true })).toBeVisible();
  await stepExport.click();
  await page.locator("#vault-path").fill(vault);
  const exportResponse = page.waitForResponse(`${jobUrl}/export`);
  await page.getByRole("button", { name: "Export Markdown →" }).click();
  const exported = await exportResponse;
  assert.ok(exported.ok(), await exported.text());
  await expect(page.getByRole("heading", { name: "Exported!" })).toBeVisible();
  const [written] = (await exported.json()).written;
  const exportedMarkdown = await readFile(written, "utf8");
  assert.ok(exportedMarkdown.includes(editedMarkdown));
  assert.ok(!exportedMarkdown.includes(originalMarkdown));
  const unexpectedErrors = consoleErrors.filter(({ text, url: resourceUrl }) => {
    const simulatedSaveFailure = resourceUrl.endsWith(new URL(pageUrl).pathname) && text.includes("status of 503");
    const unsetScanFolder = resourceUrl.endsWith("/api/scan") && text.includes("status of 400");
    return !simulatedSaveFailure && !unsetScanFolder;
  });
  assert.deepEqual(unexpectedErrors, []);
  console.log("Review kept the stale draft visible and exported the acknowledged edit.");
} finally {
  releasePut();
  await browser.close();
  await rm(vault, { recursive: true, force: true });
}
