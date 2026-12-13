import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  acknowledgeChatGPTPlan,
  getChatGPTSignIn,
  signOutChatGPT,
  startChatGPTSignIn,
  type ProviderStatus,
} from "../api/client";
import { PanelError } from "./PanelError";

interface ChatGPTPanelProps {
  provider: ProviderStatus;
  activeAccountId: string | null;
  disabled: boolean;
  onSelect: (accountId: string, model?: string) => Promise<void>;
  onRefresh: () => Promise<void>;
}

export function ChatGPTUsageLink() {
  return (
    <a
      href="https://chatgpt.com/settings/usage"
      target="_blank"
      rel="noopener noreferrer"
      className="text-accent underline underline-offset-2"
    >
      ChatGPT usage settings
    </a>
  );
}

export function ChatGPTPanel({ provider, activeAccountId, disabled, onSelect, onRefresh }: ChatGPTPanelProps) {
  const [expanded, setExpanded] = useState(false);
  const [working, setWorking] = useState(false);
  const [attemptId, setAttemptId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const accounts = provider.accounts ?? [];
  const activeAccount = accounts.find(({ id }) => id === activeAccountId);
  const blocked = disabled || working || attemptId !== null;

  useEffect(() => {
    if (!attemptId) return;
    let active = true;
    let timer: number | undefined;
    const deadline = Date.now() + 185_000;
    async function poll(id: string) {
      if (Date.now() >= deadline) {
        setAttemptId(null);
        setError("ChatGPT sign-in expired. Start sign-in again.");
        return;
      }
      try {
        const result = await getChatGPTSignIn(id);
        if (!active) return;
        setError(null);
        if (result.status === "pending") {
          timer = window.setTimeout(() => void poll(id), 750);
          return;
        }
        setAttemptId(null);
        if (result.status === "connected" || result.status === "permission_required") {
          setMessage(result.message || "ChatGPT account connected. Select it to choose a model.");
          await onRefresh();
        } else {
          setError(result.message || "ChatGPT sign-in ended. Try again.");
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Could not check ChatGPT sign-in.");
        if (err instanceof ApiError && err.status === 404) {
          setAttemptId(null);
          return;
        }
        timer = window.setTimeout(() => void poll(id), 1_500);
      }
    }
    timer = window.setTimeout(() => void poll(attemptId), 750);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [attemptId, onRefresh]);

  async function connect(accountId?: string, reconsent = false) {
    setError(null);
    setMessage(null);
    const tab = window.open("about:blank", "_blank");
    if (!tab) {
      setError("Allow this site to open a tab, then continue with ChatGPT again.");
      return;
    }
    tab.opener = null;
    setWorking(true);
    try {
      const start = await startChatGPTSignIn(accountId, reconsent);
      setAttemptId(start.attempt_id);
      tab.location.replace(start.authorization_url);
    } catch (err) {
      tab.close();
      setError(err instanceof Error ? err.message : "Could not start ChatGPT sign-in.");
    } finally {
      setWorking(false);
    }
  }

  async function cancel() {
    if (!attemptId) return;
    setWorking(true);
    setError(null);
    try {
      const result = await getChatGPTSignIn(attemptId, true);
      setAttemptId(null);
      setMessage(result.message || "ChatGPT sign-in ended.");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cancel ChatGPT sign-in.");
    } finally {
      setWorking(false);
    }
  }

  async function disconnect(accountId: string) {
    setWorking(true);
    setError(null);
    setMessage(null);
    try {
      const result = await signOutChatGPT(accountId);
      setMessage(result.revocation_confirmed
        ? "Signed out of this ChatGPT account."
        : "Signed out locally. OpenAI revocation could not be confirmed.");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign out of ChatGPT.");
    } finally {
      setWorking(false);
    }
  }

  return (
    <div className={activeAccountId ? "bg-surface-2" : ""}>
      <button
        type="button"
        className="w-full px-3 py-2.5 text-left hover:bg-surface-2"
        aria-expanded={expanded}
        onClick={() => setExpanded(!expanded)}
      >
        <span className="flex items-center gap-2 text-sm font-medium text-primary">
          {provider.display_name}
          <span className="rounded border border-default px-1.5 text-2xs font-normal text-secondary">Preview</span>
        </span>
        <span className="block truncate text-xs text-muted">
          {activeAccount?.label ?? provider.hint}
        </span>
      </button>
      {expanded && (
        <div className="space-y-2 border-t border-default bg-surface px-3 py-2.5 text-xs text-secondary">
          <p>Eligible OCR requests use your ChatGPT plan. <ChatGPTUsageLink /></p>
          {activeAccount && provider.hint && <p role="status">{provider.hint}</p>}
          {error && <PanelError message={error} />}
          {message && <p role="status">{message}</p>}
          {attemptId ? (
            <div className="flex flex-wrap items-center gap-2">
              <span role="status">Finish signing in in the browser tab.</span>
              <button type="button" className="btn-secondary text-xs" disabled={working} onClick={() => void cancel()}>
                Cancel sign-in
              </button>
            </div>
          ) : (
            <button type="button" className="btn-secondary text-xs" data-oai-siwc-button=""
              disabled={blocked || provider.state === "key_store_unavailable"} onClick={() => void connect()}>
              Continue with ChatGPT
            </button>
          )}
          {accounts.length > 0 && (
            <ul aria-label="Saved ChatGPT accounts" className="divide-y divide-default border-y border-default">
              {accounts.map((account) => (
                <li key={account.id} className="space-y-1 py-2">
                  <p className="break-all font-medium text-primary">
                    {account.label}{account.id === activeAccountId && " (active)"}
                  </p>
                  <p>{!account.signed_in ? "Signed out" : account.plan_enabled ? "Plan use enabled" : "Plan permission required"}</p>
                  <div className="flex flex-wrap gap-1">
                    {account.signed_in && (
                      <button type="button" className="btn-secondary text-xs" disabled={blocked}
                        aria-label={`Use ${account.label}`}
                        aria-pressed={account.id === activeAccountId}
                        onClick={() => { if (account.id !== activeAccountId) void onSelect(account.id); }}>
                        Use account
                      </button>
                    )}
                    <button type="button" className="btn-secondary text-xs" disabled={blocked}
                      aria-label={`Sign in to ${account.label}`} onClick={() => void connect(account.id)}>
                      Sign in again
                    </button>
                    {account.signed_in && !account.plan_enabled && (
                      <button type="button" className="btn-primary text-xs" disabled={blocked}
                        aria-label={`Enable plan use for ${account.label}`} onClick={() => void connect(account.id, true)}>
                        Enable plan use
                      </button>
                    )}
                    {account.signed_in && (
                      <button type="button" className="btn-ghost text-xs" disabled={blocked}
                        aria-label={`Sign out of ${account.label}`} onClick={() => void disconnect(account.id)}>
                        Sign out
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
          {activeAccount && provider.models.length > 0 && (
            <ul aria-label="ChatGPT models" className="space-y-1">
              {provider.models.map((slug) => (
                <li key={slug}>
                  <button
                    type="button"
                    className="btn-ghost w-full text-left text-xs aria-pressed:bg-surface-2 aria-pressed:text-accent"
                    aria-pressed={slug === provider.current_model}
                    disabled={blocked}
                    onClick={() => void onSelect(activeAccount.id, slug)}
                  >
                    {provider.model_names?.[slug] ?? slug}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function ChatGPTPlanNotice({ onRefresh }: { onRefresh: () => Promise<void> }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);

  async function dismiss() {
    if (saving) return;
    setSaving(true);
    setError(null);
    try {
      await acknowledgeChatGPTPlan();
      dialog.current?.close();
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save your confirmation.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <dialog
      ref={dialog}
      aria-labelledby="plan-notice-title"
      className="m-auto w-11/12 max-w-sm rounded-xl border border-default bg-surface p-5 text-primary shadow-warm-lg backdrop:bg-black/50"
      onCancel={(event) => {
        event.preventDefault();
        void dismiss();
      }}
    >
      <h2 id="plan-notice-title" className="font-serif text-lg font-medium">Using your ChatGPT plan</h2>
      <p className="mt-2 text-sm text-secondary">
        Eligible OCR requests with this provider use your ChatGPT plan. <ChatGPTUsageLink />
      </p>
      {error && <PanelError message={error} />}
      <button type="button" className="btn-primary mt-4 text-sm" disabled={saving} onClick={() => void dismiss()}>
        Got it
      </button>
    </dialog>
  );
}
