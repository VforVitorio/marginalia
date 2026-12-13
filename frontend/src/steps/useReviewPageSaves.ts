import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { updatePageMarkdown } from "../api/client";
import type { StreamPage } from "../lib/sse";

interface PageEditBase {
  expectedDone: boolean;
  expectedText: string;
}

interface PageEdit {
  markdown: string;
  base: PageEditBase;
}

type SaveStatus = { type: "saving" } | { type: "error"; message: string; edit: PageEdit };

/** Track persisted baselines and serialize the debounced edits of each page. */
export function useReviewPageSaves(jobId: string, setPages: Dispatch<SetStateAction<StreamPage[]>>) {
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

  const clearEditBase = useCallback((index: number) => {
    editedPages.current.delete(index);
    editBases.current.delete(index);
  }, []);

  const snapshotEditedPages = useCallback(() => new Set(editedPages.current), []);

  // Keep the editor's change handler stable while OCR updates other pages.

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

  const editPage = useCallback(
    (page: StreamPage, markdown: string) => {
      const base = editBases.current.get(page.index);
      if (!base || base.expectedDone !== page.done) return;
      editedPages.current.add(page.index);
      setPages((prev) =>
        prev.map((item) => (item.index === page.index ? { ...item, markdown } : item)),
      );
      scheduleSave(page.index, { markdown, base });
    },
    [scheduleSave, setPages],
  );

  function retrySave(index: number) {
    const save = pageSaves.get(index);
    if (save?.type === "error") scheduleSave(index, save.edit);
  }

  // Explicit navigation waits for saves. Also flush the queue on teardown.
  useEffect(() => {
    const timers = saveTimers.current;
    const pending = pendingSaves.current;
    return () => {
      timers.forEach(clearTimeout);
      pending.forEach((_, pageIndex) => savePage(pageIndex));
    };
  }, [savePage]);

  return { pageSaves, editPage, retrySave, rememberPersistedPages, clearEditBase, snapshotEditedPages };
}
