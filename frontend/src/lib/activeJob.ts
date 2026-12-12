/** Browser metadata for reopening the current job. Transcripts are loaded from the API. */

export interface ActiveJob {
  jobId: string;
  name: string;
  pageCount: number;
}

const STORAGE_KEY = "marginalia.activeJob";

/** Restore a stored job reference when its metadata has the expected shape. */
export function loadActiveJob(storage: Pick<Storage, "getItem">): ActiveJob | null {
  try {
    const stored = storage.getItem(STORAGE_KEY);
    if (!stored) return null;
    const job = JSON.parse(stored) as Partial<ActiveJob> | null;
    if (
      typeof job?.jobId !== "string" ||
      !/^[0-9a-f]{32}$/.test(job.jobId) ||
      typeof job.name !== "string" ||
      typeof job.pageCount !== "number" ||
      !Number.isSafeInteger(job.pageCount) ||
      job.pageCount < 0
    ) {
      return null;
    }
    return { jobId: job.jobId, name: job.name, pageCount: job.pageCount };
  } catch {
    return null;
  }
}

/** Write only the fields needed to reopen Review, or clear the current reference. */
export function saveActiveJob(storage: Pick<Storage, "setItem" | "removeItem">, job: ActiveJob | null): void {
  try {
    if (!job) {
      storage.removeItem(STORAGE_KEY);
      return;
    }
    const { jobId, name, pageCount } = job;
    storage.setItem(STORAGE_KEY, JSON.stringify({ jobId, name, pageCount }));
  } catch {
    // Review can still continue in the current tab if browser storage is unavailable.
  }
}
