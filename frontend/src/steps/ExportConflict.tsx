import { useEffect, useRef } from "react";
import type { ExportConflictPreview } from "../api/client";
import { Spinner } from "../components/Spinner";

interface ExportConflictProps {
  preview: ExportConflictPreview;
  busy: boolean;
  stale: boolean;
  onCancel: () => void;
  onRefresh: () => void;
  onSave: () => void;
}

const codePane = "max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-surface-2 p-3 font-mono text-xs";

/** Give the user a chance to compare both versions before creating a copy. */
export function ExportConflict({ preview, busy, stale, onCancel, onRefresh, onSave }: ExportConflictProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);

  return (
    <section className="flex flex-col gap-4" aria-labelledby="export-conflict-heading" aria-busy={busy}>
      <header>
        <h2
          id="export-conflict-heading"
          className="font-serif text-xl font-medium text-primary"
          ref={heading}
          tabIndex={-1}
        >
          Compare before saving
        </h2>
        <p className="mt-1 break-words text-sm text-secondary">
          <strong className="font-medium text-primary">{preview.path}</strong> already exists. Save the new
          transcription as <strong className="font-medium text-primary">{preview.copy_path}</strong> to keep the
          original.
        </p>
      </header>

      {preview.diff !== null && (
        <div>
          <h3 id="export-differences" className="mb-1 text-sm font-medium text-primary">Changes</h3>
          {preview.diff ? (
            <pre className={codePane} aria-labelledby="export-differences" tabIndex={0}>{preview.diff}</pre>
          ) : (
            <p className="text-sm text-secondary">The text has no line changes.</p>
          )}
        </div>
      )}

      <details className="rounded-lg border border-default p-3" open={preview.diff === null || undefined}>
        <summary className="cursor-pointer text-sm font-medium text-primary">Full Markdown versions</summary>
        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="min-w-0">
            <h3 id="export-existing" className="mb-1 text-xs font-medium text-primary">Existing file</h3>
            <pre className={codePane} aria-labelledby="export-existing" tabIndex={0}>{preview.existing}</pre>
          </div>
          <div className="min-w-0">
            <h3 id="export-generated" className="mb-1 text-xs font-medium text-primary">New transcription</h3>
            <pre className={codePane} aria-labelledby="export-generated" tabIndex={0}>{preview.generated}</pre>
          </div>
        </div>
      </details>

      <div className="flex flex-wrap gap-3">
        <button type="button" className="btn-secondary" disabled={busy} onClick={onCancel}>Cancel</button>
        {stale ? (
          <button type="button" className="btn-primary flex-1 justify-center" disabled={busy} onClick={onRefresh}>
            {busy && <Spinner size="sm" />}
            Refresh comparison
          </button>
        ) : (
          <button type="button" className="btn-primary flex-1 justify-center" disabled={busy} onClick={onSave}>
            {busy && <Spinner size="sm" />}
            Save as copy
          </button>
        )}
      </div>
    </section>
  );
}
