import { describe, expect, it } from "vitest";

import { loadActiveJob, saveActiveJob } from "./activeJob";

const job = { jobId: "7b7cc5f460cb4e1ab31a2cc163e9537f", name: "Notebook", pageCount: 2 };

function browserStorage() {
  const entries = new Map<string, string>();
  return {
    entries,
    getItem: (key: string) => entries.get(key) ?? null,
    setItem: (key: string, value: string) => entries.set(key, value),
    removeItem: (key: string) => entries.delete(key),
  };
}

describe("active job recovery", () => {
  it("restores only the metadata needed to reopen Review", () => {
    const storage = browserStorage();
    const jobWithExtraFields = { ...job, markdown: "Private transcript", apiKey: "Private credential" };
    saveActiveJob(storage, jobWithExtraFields);

    expect(loadActiveJob(storage)).toEqual(job);
    expect([...storage.entries.values()]).toEqual([JSON.stringify(job)]);
  });

  it("clears the active reference when finishing or forgetting the job", () => {
    const storage = browserStorage();
    saveActiveJob(storage, job);
    saveActiveJob(storage, null);

    expect(loadActiveJob(storage)).toBeNull();
    expect(storage.entries.size).toBe(0);
  });

  it("handles invalid stored metadata", () => {
    const storage = browserStorage();
    storage.setItem("marginalia.activeJob", '{"jobId":"invalid","name":"Notebook","pageCount":2}');

    expect(loadActiveJob(storage)).toBeNull();
  });
});
