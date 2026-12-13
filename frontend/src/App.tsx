/**
 * App — root of the marginalia SPA.
 *
 * Owns the three-step flow state machine: Import → Review → Export.
 * Animates step transitions with browser animations. Loads provider and
 * settings data once and passes them down.
 *
 * Theme is managed by ThemeToggle (persisted to localStorage).
 */

import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";

import {
  CHATGPT_PROVIDER_ID,
  getProvidersStatus,
  getSettings,
  selectProvider,
  type ProvidersStatusResponse,
  type Settings,
} from "./api/client";
import { loadActiveJob, saveActiveJob } from "./lib/activeJob";
import { animateStepSwap, prefersReducedMotion } from "./lib/motion";

import { StepIndicator } from "./components/StepIndicator";
import { ChatGPTPlanNotice } from "./components/ChatGPTPanel";
import { ProviderPicker } from "./components/ProviderPicker";
import { ThemeToggle } from "./components/ThemeToggle";
import { OnboardingModal } from "./components/OnboardingModal";

import { Import } from "./steps/Import";

const Review = lazy(() => import("./steps/Review").then(({ Review }) => ({ default: Review })));
const Export = lazy(() => import("./steps/Export").then(({ Export }) => ({ default: Export })));

// ── Flow state machine ────────────────────────────────────────────────────────

type Step = "import" | "review" | "export";

const STEP_INDEX: Record<Step, number> = {
  import: 0,
  review: 1,
  export: 2,
};

const STEP_BY_INDEX: Step[] = ["import", "review", "export"];

// ── Component ─────────────────────────────────────────────────────────────────

export default function App() {
  const [activeJob, setActiveJob] = useState(() => loadActiveJob(localStorage));
  const [step, setStep] = useState<Step>(() => (activeJob ? "review" : "import"));
  const [reviewExportReady, setReviewExportReady] = useState(false);
  const reviewExportReadyRef = useRef(false);
  const [reviewHasPendingWork, setReviewHasPendingWork] = useState(false);
  const reviewHasPendingWorkRef = useRef(false);

  const handleExportReadyChange = useCallback((ready: boolean) => {
    reviewExportReadyRef.current = ready;
    setReviewExportReady(ready);
  }, []);
  const handlePendingWorkChange = useCallback((pending: boolean) => {
    reviewHasPendingWorkRef.current = pending;
    setReviewHasPendingWork(pending);
  }, []);

  const reviewNavigationBlocked = step === "review" && reviewHasPendingWork;
  const exportStepAvailable = step === "export" || reviewExportReady;
  const maxStep = activeJob ? (exportStepAvailable ? STEP_INDEX.export : STEP_INDEX.review) : STEP_INDEX.import;

  const [providerSnapshot, setProviderSnapshot] = useState<ProvidersStatusResponse | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [providersLoading, setProvidersLoading] = useState(true);
  const [providerSelectPending, setProviderSelectPending] = useState(false);
  const [providerSelectError, setProviderSelectError] = useState<string | null>(null);
  const providerRequest = useRef(0);

  const activeProvider = providerSnapshot?.settings_readable ? providerSnapshot.active : null;
  const shownProvider = providerSnapshot?.providers.find(({ id }) => id === activeProvider);
  const shownAccount = shownProvider?.requires_account ? providerSnapshot?.active_account_id ?? null : null;
  const needsProviderAccount = Boolean(shownProvider?.requires_account && !shownAccount);
  const chatGPTNeedsSetup = shownProvider?.id === CHATGPT_PROVIDER_ID && shownProvider.state !== "ready";
  const showChatGPTPlanNotice = providerSnapshot?.providers.some(({ id, plan_notice }) =>
    id === CHATGPT_PROVIDER_ID && plan_notice
  );
  const shownSelection = shownProvider?.current_model?.trim() && !needsProviderAccount && !chatGPTNeedsSetup
    ? { provider_id: shownProvider.id, model: shownProvider.current_model, account_id: shownAccount }
    : null;

  // First-run onboarding gate — cleared to false once the user sees it.
  const [showOnboarding, setShowOnboarding] = useState<boolean>(
    () => localStorage.getItem("marginalia.onboarded") !== "1",
  );

  // Ref for the animated step container.
  const stepContainerRef = useRef<HTMLDivElement>(null);
  const cancelStepAnimation = useRef<(() => void) | null>(null);

  useEffect(() => () => cancelStepAnimation.current?.(), []);

  // ── Bootstrap: load settings + providers ────────────────────────────────

  useEffect(() => {
    // Theme is applied before first paint by the inline script in index.html
    // (FE-17) — nothing to do here.

    // Non-blocking — render the Import step even if backend is down.
    let active = true;
    const requestId = ++providerRequest.current;
    Promise.allSettled([getProvidersStatus(), getSettings()]).then(([prov, sett]) => {
      if (!active) return;
      if (prov.status === "fulfilled" && requestId === providerRequest.current) setProviderSnapshot(prov.value);
      if (sett.status === "fulfilled") setSettings(sett.value);
      setProvidersLoading(false);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!reviewHasPendingWork) return;
    const warnBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warnBeforeUnload);
    return () => window.removeEventListener("beforeunload", warnBeforeUnload);
  }, [reviewHasPendingWork]);

  // ── Step transition ──────────────────────────────────────────────────────

  function canLeaveReview() {
    return step !== "review" || !reviewHasPendingWorkRef.current;
  }

  function transitionToStep(nextStep: Step) {
    function transitionAllowed() {
      return canLeaveReview() && (nextStep !== "export" || reviewExportReadyRef.current);
    }

    if (!transitionAllowed()) return;
    const el = stepContainerRef.current;

    function swapStep() {
      // A save or a lifecycle request can start while Review is fading out.
      if (transitionAllowed()) setStep(nextStep);
      el?.focus({ preventScroll: true });
    }

    cancelStepAnimation.current?.();
    cancelStepAnimation.current = null;
    if (!el || prefersReducedMotion()) {
      swapStep();
      return;
    }

    const exitY = nextStep === "import" ? 20 : -20;
    cancelStepAnimation.current = animateStepSwap(el, exitY, 200, 250, swapStep);
  }

  // ── Event handlers ───────────────────────────────────────────────────────

  function handleJobCreated(jobId: string, name: string, pageCount: number) {
    handleExportReadyChange(false);
    const job = { jobId, name, pageCount };
    saveActiveJob(localStorage, job);
    setActiveJob(job);
    transitionToStep("review");
  }

  function handleGoExport() {
    if (!activeJob || step !== "review" || !reviewExportReadyRef.current) return;
    transitionToStep("export");
  }

  function handleBackToReview() {
    transitionToStep("review");
  }

  function handleDone() {
    if (!canLeaveReview()) return;
    handleExportReadyChange(false);
    saveActiveJob(localStorage, null);
    setActiveJob(null);
    transitionToStep("import");
  }

  function handleForget() {
    handlePendingWorkChange(false);
    handleDone();
  }

  function handleStepClick(index: number) {
    if (index > maxStep) return;
    const target = STEP_BY_INDEX[index];
    if (!target || target === step) return;
    if (target === "export") handleGoExport();
    else transitionToStep(target);
  }

  function handleBackToImport() {
    transitionToStep("import");
  }

  function handleOnboardingClose() {
    localStorage.setItem("marginalia.onboarded", "1");
    setShowOnboarding(false);
  }

  const refreshProviders = useCallback(async () => {
    const requestId = ++providerRequest.current;
    try {
      const fresh = await getProvidersStatus();
      if (requestId === providerRequest.current) setProviderSnapshot(fresh);
    } catch {
      // Backend unreachable — keep the last known status.
    }
  }, []);

  /**
   * Selects a provider/model. Tracks a pending flag so ProviderPicker can show a
   * busy state on the row, and never throws — a failure is captured in
   * providerSelectError for the picker to surface instead of becoming an
   * unhandled rejection (this used to await two round-trips with no try/catch
   * and no busy state at all).
   *
   * Returns whether the selection succeeded so the picker only closes its
   * popover on success — on failure it stays open with the error visible.
   */
  async function handleProviderSelect(providerId: string, model?: string, accountId?: string): Promise<boolean> {
    setProviderSelectPending(true);
    setProviderSelectError(null);
    try {
      const updated = await selectProvider({ provider_id: providerId, model, account_id: accountId });
      setSettings(updated);
      await refreshProviders();
      return true;
    } catch (err) {
      setProviderSelectError(err instanceof Error ? err.message : "Could not select the provider.");
      return false;
    } finally {
      setProviderSelectPending(false);
    }
  }

  // ── Render ───────────────────────────────────────────────────────────────

  return (
    <>
      {showChatGPTPlanNotice && !showOnboarding && <ChatGPTPlanNotice onRefresh={refreshProviders} />}
      {showOnboarding && (
        <OnboardingModal onClose={handleOnboardingClose} />
      )}

      <div className="min-h-screen flex flex-col bg-surface transition-colors duration-300">
        {/* ── Header ──────────────────────────────────────────────────── */}
        <header className="border-b border-default bg-surface sticky top-0 z-30">
          <div className="max-w-5xl mx-auto px-4 sm:px-6 py-2 sm:h-14 sm:py-0 flex flex-wrap items-center gap-x-3 gap-y-2 sm:gap-4">
            {/* Wordmark */}
            <a
              href="/"
              onClick={(event) => {
                if (!canLeaveReview()) event.preventDefault();
              }}
              className="order-1 font-serif italic text-xl text-primary tracking-tight select-none flex-shrink-0"
              aria-label="marginalia home"
            >
              marginalia
            </a>

            {/* Step indicator — own row on mobile, centred inline on sm+ */}
            <div className="order-3 sm:order-2 w-full sm:w-auto sm:flex-1 flex justify-center">
              <StepIndicator
                current={STEP_INDEX[step]}
                maxStep={maxStep}
                onStepClick={reviewNavigationBlocked ? undefined : handleStepClick}
              />
            </div>

            {/* Controls */}
            <div className="order-2 sm:order-3 ml-auto sm:ml-0 flex items-center gap-2 flex-shrink-0">
              <ProviderPicker
                status={providerSnapshot?.providers ?? null}
                active={activeProvider}
                activeAccountId={providerSnapshot?.active_account_id ?? null}
                loading={providersLoading}
                selecting={providerSelectPending}
                selectError={providerSelectError}
                onSelect={handleProviderSelect}
                onRefresh={refreshProviders}
              />

              {/* Guide button — reopens the onboarding modal at any time */}
              <button
                type="button"
                aria-label="Open guide"
                title="Guide"
                className="btn-secondary flex items-center gap-1.5 text-xs px-2.5 py-1.5"
                onClick={() => setShowOnboarding(true)}
              >
                <svg className="w-3.5 h-3.5" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                  <circle cx="8" cy="8" r="6.5" stroke="currentColor" strokeWidth="1.3" />
                  <path
                    d="M6.5 6a1.5 1.5 0 1 1 2.5 1.13C8.5 7.5 8 7.9 8 8.5V9"
                    stroke="currentColor"
                    strokeWidth="1.3"
                    strokeLinecap="round"
                  />
                  <circle cx="8" cy="11" r="0.65" fill="currentColor" />
                </svg>
                <span className="hidden sm:inline">Guide</span>
              </button>

              <ThemeToggle />
            </div>
          </div>
        </header>

        {/* ── Main content ─────────────────────────────────────────────── */}
        <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-8">
          <div ref={stepContainerRef} tabIndex={-1} className="outline-none">

            {step === "import" && (
              <Import selection={shownSelection} onJobCreated={handleJobCreated} />
            )}

            <Suspense
              fallback={
                <p role="status" className="text-sm text-secondary">
                  Loading {step === "review" ? "Review" : "Export"}…
                </p>
              }
            >
              {step === "review" && activeJob && (
                <Review
                  jobId={activeJob.jobId}
                  jobName={activeJob.name}
                  pageCount={activeJob.pageCount}
                  selection={shownProvider?.state === "ready" ? shownSelection : null}
                  needsProviderAccount={needsProviderAccount}
                  providers={providerSnapshot?.providers ?? null}
                  selectingProvider={providerSelectPending}
                  onExport={handleGoExport}
                  onExportReadyChange={handleExportReadyChange}
                  onPendingWorkChange={handlePendingWorkChange}
                  onBack={handleBackToImport}
                  onForget={handleForget}
                />
              )}

              {step === "export" && activeJob && (
                <Export
                  jobId={activeJob.jobId}
                  jobName={activeJob.name}
                  settings={settings}
                  onBack={handleBackToReview}
                  onDone={handleDone}
                  onSettingsChange={setSettings}
                />
              )}
            </Suspense>
          </div>
        </main>

        {/* ── Footer ──────────────────────────────────────────────────── */}
        <footer className="border-t border-default py-4 text-center">
          <p className="text-2xs text-muted">
            marginalia · Handwritten PDF to Markdown
          </p>
        </footer>
      </div>
    </>
  );
}
