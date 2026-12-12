/**
 * React hook for streaming OCR job events.
 *
 * Extracted from sse.ts so that the SSE transport layer (connectJobStream,
 * SseEvent, SseHandlers) stays framework-agnostic while this hook lives in
 * its own module with React as an explicit dependency.
 */

import { useEffect, useEffectEvent } from "react";
import { connectJobStream, type SseEvent } from "./sse";

/**
 * Streams OCR events for a job and dispatches them via a reducer-style updater.
 * Call it with null jobId to be a no-op.
 *
 * Usage:
 *   useJobStream(jobId, (event) => {
 *     if (event.type === "page_delta") setMarkdown(i, prev => prev + event.text);
 *   });
 */
export function useJobStream(
  jobId: string | null,
  onEvent: (event: SseEvent) => void,
  onClose?: () => void,
  onError?: () => void,
): void {
  const dispatchEvent = useEffectEvent(onEvent);
  const dispatchClose = useEffectEvent(() => onClose?.());
  const dispatchError = useEffectEvent(() => onError?.());

  useEffect(() => {
    if (!jobId) return;

    const cleanup = connectJobStream(jobId, {
      onEvent: (event) => dispatchEvent(event),
      // onClose = terminal (run finished); onError = network drop (interrupted).
      onClose: () => dispatchClose(),
      onError: () => dispatchError(),
    });

    return cleanup;
  }, [jobId]);
}
