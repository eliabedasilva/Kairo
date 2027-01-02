import { useEffect, useRef, useState } from "react";

import {
  ApiRequestError,
  errorText,
  downloadRender,
  generatePreviews,
  getPreviewStatus,
  getRenderState,
  renderCut,
  selectCandidate,
  type PreviewGenerationStatus,
  type RenderCut,
  type RenderCutStatus,
  type RenderPanel,
  type RenderState,
} from "../api";
import ConfirmDialog from "../components/ConfirmDialog";
import BusySteps from "../components/BusySteps";
import StatusMessage from "../components/StatusMessage";
import { useToast } from "../components/ToastProvider";

const STATUS_LABELS: Record<RenderCutStatus, string> = {
  incomplete: "Panels incomplete",
  no_preview: "No preview",
  ready: "Ready",
  rendered: "Generated",
};

const PREVIEW_STEPS = ["Generating candidate frames"];

interface PreviewsTabProps {
  refreshVersion?: number;
}

interface GenerationSummary {
  ok: number;
  failed: number;
  total: number;
}

function selectionKey(cutId: string, panelIndex: number): string {
  return `${cutId}:${panelIndex}`;
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

function cutDuration(cut: RenderCut): string {
  if (cut.start === null || cut.end === null) {
    return "";
  }
  return `${cut.start.toFixed(1)}s–${cut.end.toFixed(1)}s`;
}

function statusTone(
  cut: RenderCut,
  generating: Set<string>,
  errors: Record<string, string>,
): string {
  if (generating.has(cut.cut_id)) {
    return "busy";
  }
  if (errors[cut.cut_id]) {
    return "error";
  }
  return cut.status;
}

function statusLabel(
  cut: RenderCut,
  generating: Set<string>,
  errors: Record<string, string>,
): string {
  if (generating.has(cut.cut_id)) {
    return "Generating…";
  }
  if (errors[cut.cut_id]) {
    return "Failed";
  }
  return STATUS_LABELS[cut.status];
}

function ChevronIcon({ direction }: { direction: "prev" | "next" }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d={direction === "prev" ? "M15 18l-6-6 6-6" : "M9 18l6-6-6-6"} />
    </svg>
  );
}

function missingPrerequisite(state: RenderState): string | null {
  if (!state.video.exists) {
    return "Upload a video in the Chat tab first.";
  }
  if (!state.transcript.exists) {
    return "Transcribe the video in the Chat tab first.";
  }
  if (!state.panels.exists) {
    return "Confirm the cuts and panels in the Chat tab first.";
  }
  return null;
}

function summaryText(summary: GenerationSummary): string {
  if (summary.failed === 0) {
    return `Generated ${summary.ok} of ${summary.total} ${summary.total === 1 ? "image" : "images"}.`;
  }
  if (summary.ok === 0) {
    return `No images were generated. ${count(summary.failed, "cut failed", "cuts failed")}; use Retry in the cut list.`;
  }
  return `Generated ${summary.ok} of ${summary.total} images. ${count(summary.failed, "cut failed", "cuts failed")}; use Retry in the cut list.`;
}

export default function PreviewsTab({ refreshVersion = 0 }: PreviewsTabProps) {
  const [state, setState] = useState<RenderState | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewStatus, setPreviewStatus] =
    useState<PreviewGenerationStatus | null>(null);
  const [previewStartedAt, setPreviewStartedAt] = useState<number | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [confirmRegenerate, setConfirmRegenerate] = useState(false);
  const [generationSummary, setGenerationSummary] =
    useState<GenerationSummary | null>(null);
  const [generating, setGenerating] = useState<Set<string>>(new Set());
  const [generationErrors, setGenerationErrors] = useState<
    Record<string, string>
  >({});
  const [selectionBusy, setSelectionBusy] = useState<string | null>(null);
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const [activeCutId, setActiveCutId] = useState<string | null>(null);
  const [failedImages, setFailedImages] = useState<Set<string>>(new Set());

  const { showToast } = useToast();
  const localRequestRef = useRef(false);

  function applyState(next: RenderState, resetChecks = false) {
    setState(next);
    setActiveCutId((current) => {
      if (current && next.cuts.some((cut) => cut.cut_id === current)) {
        return current;
      }
      return (
        next.cuts.find((cut) => cut.status !== "incomplete")?.cut_id ??
        next.cuts[0]?.cut_id ??
        null
      );
    });
    setChecked((previous) => {
      if (resetChecks) {
        return Object.fromEntries(
          next.cuts.map((cut) => [cut.cut_id, cut.status !== "incomplete"]),
        );
      }
      const merged = { ...previous };
      const ids = new Set(next.cuts.map((cut) => cut.cut_id));
      for (const key of Object.keys(merged)) {
        if (!ids.has(key)) {
          delete merged[key];
        }
      }
      for (const cut of next.cuts) {
        if (cut.status === "incomplete") {
          merged[cut.cut_id] = false;
        } else if (!(cut.cut_id in merged)) {
          merged[cut.cut_id] = true;
        }
      }
      return merged;
    });
  }

  async function load() {
    setLoading(true);
    setLoadError(null);
    try {
      const [next, status] = await Promise.all([
        getRenderState(),
        getPreviewStatus().catch(() => null),
      ]);
      applyState(next, true);
      setPreviewStatus(status?.active ? status : null);
    } catch (error) {
      setLoadError(errorText(error));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    // Reload after a global Clear.
  }, [refreshVersion]);

  const previewRunning = previewBusy || Boolean(previewStatus?.active);

  useEffect(() => {
    if (!previewRunning) {
      return;
    }
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const job = await getPreviewStatus();
        if (cancelled) {
          return;
        }
        if (!job.active) {
          if (!localRequestRef.current) {
            try {
              const next = await getRenderState();
              if (cancelled) {
                return;
              }
              applyState(next, true);
              setPreviewStatus(null);
              setPreviewBusy(false);
              setPreviewStartedAt(null);
            } catch (error) {
              if (cancelled) {
                return;
              }
              setPreviewStatus(null);
              setPreviewBusy(false);
              setPreviewStartedAt(null);
              setPreviewError(errorText(error));
            }
            return;
          }
        } else {
          setPreviewStatus(job);
        }
      } catch {
        // Keep polling through transient failures while generation runs.
      }
      if (!cancelled) {
        timer = window.setTimeout(poll, 600);
      }
    };
    timer = window.setTimeout(poll, 600);
    return () => {
      cancelled = true;
      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
    };
  }, [previewRunning]);

  async function handleGeneratePreviews(): Promise<boolean> {
    const startedAt = Date.now();
    localRequestRef.current = true;
    setPreviewBusy(true);
    setPreviewStartedAt(startedAt);
    setPreviewError(null);
    setSelectionError(null);
    setGenerationSummary(null);
    try {
      const next = await generatePreviews();
      setPreviewStatus(null);
      applyState(next, true);
      const frames = next.cuts.reduce(
        (total, cut) =>
          total +
          cut.panels.reduce(
            (panelTotal, panel) => panelTotal + panel.candidates.length,
            0,
          ),
        0,
      );
      showToast(
        `Previews ready: ${count(next.cuts.length, "cut", "cuts")}, ${count(frames, "candidate frame", "candidate frames")}.`,
      );
      return true;
    } catch (error) {
      if (error instanceof ApiRequestError && error.code === "busy") {
        try {
          const job = await getPreviewStatus();
          if (job.active) {
            setPreviewStatus(job);
            return true;
          }
        } catch {
          // Fall through to the original busy error.
        }
      }
      setPreviewStatus(null);
      setPreviewError(errorText(error));
      return false;
    } finally {
      localRequestRef.current = false;
      setPreviewBusy(false);
      setPreviewStartedAt(null);
    }
  }

  async function handleRegenerate() {
    if (await handleGeneratePreviews()) {
      setConfirmRegenerate(false);
    }
  }

  async function generateCuts(targets: RenderCut[]) {
    if (!targets.length) {
      return;
    }
    setSelectionError(null);
    setDownloadError(null);
    setGenerationSummary(null);
    setGenerating(new Set(targets.map((cut) => cut.cut_id)));

    let ok = 0;
    let failed = 0;
    for (const cut of targets) {
      try {
        applyState(await renderCut(cut.cut_id));
        ok += 1;
        setGenerationErrors((previous) => {
          if (!previous[cut.cut_id]) {
            return previous;
          }
          const next = { ...previous };
          delete next[cut.cut_id];
          return next;
        });
      } catch (error) {
        failed += 1;
        setGenerationErrors((previous) => ({
          ...previous,
          [cut.cut_id]: errorText(error),
        }));
      } finally {
        setGenerating((previous) => {
          const next = new Set(previous);
          next.delete(cut.cut_id);
          return next;
        });
      }
    }
    const summary: GenerationSummary = { ok, failed, total: targets.length };
    if (failed > 0) {
      setGenerationSummary(summary);
    } else {
      setGenerationSummary(null);
      showToast(summaryText(summary));
    }
  }

  async function selectPanelCandidate(
    cut: RenderCut,
    panel: RenderPanel,
    next: number,
  ) {
    if (!panel.candidates.length || next === (panel.selected ?? 0)) {
      return;
    }
    const key = selectionKey(cut.cut_id, panel.panel_index);
    setSelectionBusy(key);
    setSelectionError(null);
    setGenerationSummary(null);
    try {
      applyState(
        await selectCandidate(cut.cut_id, panel.panel_index, next),
      );
    } catch (error) {
      setSelectionError(errorText(error));
    } finally {
      setSelectionBusy(null);
    }
  }

  async function handleShift(
    cut: RenderCut,
    panel: RenderPanel,
    delta: number,
  ) {
    if (!panel.candidates.length) {
      return;
    }
    const current = panel.selected ?? 0;
    const next =
      (current + delta + panel.candidates.length) % panel.candidates.length;
    await selectPanelCandidate(cut, panel, next);
  }

  async function handleGenerateImages() {
    if (!state) {
      return;
    }
    const targets = state.cuts.filter(
      (cut) => checked[cut.cut_id] && cut.status !== "incomplete",
    );
    if (!targets.length) {
      setSelectionError("Select at least one cut to generate.");
      return;
    }
    await generateCuts(targets);
  }

  async function handleDownload() {
    const ids = renderedChecked.map((cut) => cut.cut_id);
    if (!ids.length) {
      return;
    }
    setDownloading(true);
    setDownloadError(null);
    try {
      const filename = await downloadRender(ids);
      showToast(`Downloaded ${filename}.`);
    } catch (error) {
      setDownloadError(errorText(error));
    } finally {
      setDownloading(false);
    }
  }

  function markImageFailed(src: string) {
    setFailedImages((previous) => {
      if (previous.has(src)) {
        return previous;
      }
      const next = new Set(previous);
      next.add(src);
      return next;
    });
  }

  const cuts = state?.cuts ?? [];
  const prerequisite = state ? missingPrerequisite(state) : null;
  const activeCut =
    cuts.find((cut) => cut.cut_id === activeCutId) ?? cuts[0] ?? null;
  const checkedCuts = cuts.filter(
    (cut) => checked[cut.cut_id] && cut.status !== "incomplete",
  );
  const renderedChecked = checkedCuts.filter(
    (cut) => cut.status === "rendered",
  );
  const hasIncomplete = cuts.some((cut) => cut.status === "incomplete");
  const isGenerating = generating.size > 0;
  const previewsStale = Boolean(
    state?.previews.exists &&
      (state.previews.outdated ||
        cuts.some((cut) => cut.status === "no_preview")),
  );
  const canGeneratePreviews = Boolean(
    state?.panels.exists &&
      state.video.exists &&
      state.transcript.exists &&
      !hasIncomplete,
  );
  const downloadLabel =
    renderedChecked.length === 1
      ? "Download image"
      : `Download ${renderedChecked.length} images (.zip)`;
  const busy = previewRunning || isGenerating || downloading;
  const previewReattached = Boolean(previewStatus?.active) && !previewBusy;
  const previewStep =
    previewStatus && previewStatus.total_panels > 0
      ? `Generating previews (${previewStatus.completed_panels} of ${previewStatus.total_panels} panels)`
      : PREVIEW_STEPS[0];
  const previewStartMs = previewStatus?.started_at_ms ?? previewStartedAt;
  const previewProgress = previewRunning ? (
    <>
      {previewReattached && (
        <StatusMessage tone="info">
          Previews are already being generated.
        </StatusMessage>
      )}
      <BusySteps steps={[previewStep]} active={0} startedAt={previewStartMs} />
    </>
  ) : null;

  return (
    <section
      className="tab-panel previews-panel"
      aria-labelledby="previews-title"
      aria-busy={loading || busy}
    >
      <div className="tab-heading">
        <h2 id="previews-title">Previews</h2>
        <p className="muted">
          Pick one candidate frame per panel and generate the 1080x1620 image.
        </p>
      </div>

      {loadError && (
        <StatusMessage
          tone="error"
          action={{ label: "Try again", onClick: () => void load() }}
        >
          {loadError}
        </StatusMessage>
      )}

      {previewError && !confirmRegenerate && (
        <StatusMessage
          tone="error"
          actions={
            canGeneratePreviews && !previewRunning
              ? [
                  {
                    label: "Generate previews",
                    onClick: () => void handleGeneratePreviews(),
                  },
                ]
              : undefined
          }
        >
          {previewError}
        </StatusMessage>
      )}

      {selectionError && (
        <StatusMessage tone="error">{selectionError}</StatusMessage>
      )}

      {loading && !state && (
        <StatusMessage tone="info">Loading previews…</StatusMessage>
      )}

      {state && prerequisite && (
        <p className="empty-state">{prerequisite}</p>
      )}

      {state && !prerequisite && state.panels.exists && cuts.length === 0 && (
        <p className="empty-state">
          No cuts are confirmed yet. Confirm them in the Chat tab first.
        </p>
      )}

      {state &&
        !prerequisite &&
        cuts.length > 0 &&
        !state.previews.exists && (
          <div className="previews-cta">
            <p>
              The confirmed cuts are ready. Generate candidate frames for every
              panel, then choose the frames you want.
            </p>
            {hasIncomplete && (
              <p className="banner banner--error" role="alert">
                One or more cuts have incomplete panels. Fix them in the Chat
                tab before generating previews.
              </p>
            )}
            <button
              type="button"
              onClick={() => void handleGeneratePreviews()}
              disabled={previewRunning || !canGeneratePreviews}
            >
              {previewRunning ? "Generating previews…" : "Generate previews"}
            </button>
            {previewProgress}
          </div>
        )}

      {state && !prerequisite && state.previews.exists && (
        <>
          {previewsStale && (
            <>
              <div className="previews-banner">
                <p className="banner banner--error" role="alert">
                  The confirmed cuts changed. Generate the previews again; the
                  current frame choices will be replaced.
                </p>
                <button
                  type="button"
                  onClick={() => void handleGeneratePreviews()}
                  disabled={previewRunning || !canGeneratePreviews}
                >
                  {previewRunning ? "Generating…" : "Generate previews"}
                </button>
              </div>
              {previewProgress}
            </>
          )}

          {previewRunning && !previewsStale && (
            <div className="previews-banner">{previewProgress}</div>
          )}

          {hasIncomplete && (
            <p className="banner banner--error" role="alert">
              One or more cuts have incomplete panels. Fix them in the Chat tab
              before generating.
            </p>
          )}

          <div className="previews-layout">
            <aside className="previews-cuts" aria-label="Confirmed cuts">
              <h3>Confirmed cuts</h3>
              <ul>
                {cuts.map((cut) => {
                  const tone = statusTone(cut, generating, generationErrors);
                  return (
                    <li
                      key={cut.cut_id}
                      className={
                        activeCut?.cut_id === cut.cut_id
                          ? "previews-cut-row is-active"
                          : "previews-cut-row"
                      }
                    >
                      <input
                        type="checkbox"
                        checked={checked[cut.cut_id] ?? false}
                        disabled={
                          cut.status === "incomplete" ||
                          previewsStale ||
                          isGenerating
                        }
                        onChange={(event) =>
                          setChecked((previous) => ({
                            ...previous,
                            [cut.cut_id]: event.target.checked,
                          }))
                        }
                        aria-label={`Include ${cut.cut_id} in generation`}
                      />
                      <div className="previews-cut-main">
                        <button
                          type="button"
                          className="previews-cut-button"
                          aria-pressed={activeCut?.cut_id === cut.cut_id}
                          onClick={() => setActiveCutId(cut.cut_id)}
                        >
                          <span className="previews-cut-title">
                            {cut.title || cut.cut_id}
                          </span>
                          <span className="previews-cut-meta">
                            {cut.cut_id}
                            {cutDuration(cut) ? ` · ${cutDuration(cut)}` : ""}
                          </span>
                          <span
                            className={`previews-status previews-status--${tone}`}
                          >
                            {statusLabel(cut, generating, generationErrors)}
                          </span>
                        </button>
                        {generationErrors[cut.cut_id] && (
                          <div className="previews-cut-problem">
                            <span className="previews-cut-error">
                              {generationErrors[cut.cut_id]}
                            </span>
                            <button
                              type="button"
                              className="key-action"
                              onClick={() => void generateCuts([cut])}
                              disabled={
                                isGenerating || previewRunning || previewsStale
                              }
                            >
                              Retry
                            </button>
                          </div>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
              <p className="previews-cuts-summary">
                {checkedCuts.length} of {cuts.length} cuts selected
                <br />
                {renderedChecked.length} generated
              </p>
            </aside>

            <div className="previews-stage">
              {activeCut ? (
                <>
                  <div className="previews-stage-heading">
                    <div>
                      <h3>{activeCut.title || activeCut.cut_id}</h3>
                      <p className="muted">
                        {activeCut.cut_id}
                        {cutDuration(activeCut)
                          ? ` · ${cutDuration(activeCut)}`
                          : ""}
                      </p>
                    </div>
                    <span
                      className={`previews-status previews-status--${statusTone(
                        activeCut,
                        generating,
                        generationErrors,
                      )}`}
                    >
                      {statusLabel(activeCut, generating, generationErrors)}
                    </span>
                  </div>

                  {activeCut.status === "incomplete" ? (
                    <p className="banner banner--error" role="alert">
                      {activeCut.detail ??
                        "This cut does not have six valid panels."}
                    </p>
                  ) : activeCut.panels.length === 0 ? (
                    <p className="empty-state">
                      No preview frames for this cut. Generate the previews
                      again.
                    </p>
                  ) : (
                    <div
                      className="previews-grid"
                      aria-label={`Panels for ${activeCut.title || activeCut.cut_id}`}
                    >
                      {activeCut.panels.map((panel) => {
                        const selected = panel.selected ?? 0;
                        const candidate = panel.candidates[selected];
                        const panelBusy =
                          selectionBusy ===
                          selectionKey(activeCut.cut_id, panel.panel_index);
                        const canShift =
                          panel.candidates.length > 1 &&
                          !panelBusy &&
                          !previewsStale &&
                          !isGenerating &&
                          !previewRunning;
                        const imageMissing = candidate
                          ? failedImages.has(candidate.image)
                          : false;
                        return (
                          <article
                            className="preview-card"
                            key={panel.panel_index}
                            aria-busy={panelBusy}
                          >
                            <div className="preview-frame">
                              {candidate && !imageMissing ? (
                                <img
                                  src={candidate.image}
                                  alt={`${activeCut.cut_id} panel ${panel.panel_index}, frame ${selected + 1}`}
                                  loading="lazy"
                                  onError={() => markImageFailed(candidate.image)}
                                />
                              ) : (
                                <div className="preview-placeholder">
                                  {imageMissing ? "Frame unavailable" : "No frame"}
                                </div>
                              )}
                              <p className="preview-caption">{panel.text}</p>
                              {panel.candidates.length > 0 && (
                                <span className="preview-counter">
                                  {panelBusy
                                    ? "Saving…"
                                    : `${selected + 1}/${panel.candidates.length}`}
                                </span>
                              )}
                              <button
                                type="button"
                                className="preview-arrow preview-arrow--prev"
                                aria-label={`Previous frame for panel ${panel.panel_index}`}
                                disabled={!canShift}
                                onClick={() =>
                                  void handleShift(activeCut, panel, -1)
                                }
                              >
                                <ChevronIcon direction="prev" />
                              </button>
                              <button
                                type="button"
                                className="preview-arrow preview-arrow--next"
                                aria-label={`Next frame for panel ${panel.panel_index}`}
                                disabled={!canShift}
                                onClick={() =>
                                  void handleShift(activeCut, panel, 1)
                                }
                              >
                                <ChevronIcon direction="next" />
                              </button>
                            </div>
                          </article>
                        );
                      })}
                    </div>
                  )}

                </>
              ) : (
                <p className="empty-state">Select a cut to preview its panels.</p>
              )}
            </div>

            <aside className="previews-rail" aria-label="Preview actions">
              <div className="previews-rail-label">Output</div>
              <div className="previews-rail-stats">
                <p>
                  {checkedCuts.length} of {cuts.length} cuts selected
                </p>
                <p>{renderedChecked.length} generated</p>
              </div>
              <div className="previews-rail-divider" />
              <div className="previews-actions">
                <div className="previews-action-row">
                  <button
                    type="button"
                    onClick={() => void handleGenerateImages()}
                    disabled={
                      !checkedCuts.length || busy || previewsStale || hasIncomplete
                    }
                  >
                    {isGenerating ? "Generating images…" : "Generate images"}
                  </button>
                  {!previewsStale && (
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => {
                        setPreviewError(null);
                        setConfirmRegenerate(true);
                      }}
                      disabled={busy || !canGeneratePreviews}
                      title="Uses Candidate frames per panel from Settings."
                    >
                      Regenerate previews
                    </button>
                  )}
                  {renderedChecked.length > 0 && (
                    <button
                      type="button"
                      className="previews-download"
                      onClick={() => void handleDownload()}
                      disabled={busy || !renderedChecked.length}
                    >
                      {downloading ? "Preparing…" : downloadLabel}
                    </button>
                  )}
                </div>
              </div>
              {generationSummary && (
                <StatusMessage
                  tone={generationSummary.failed > 0 ? "error" : "success"}
                >
                  {summaryText(generationSummary)}
                </StatusMessage>
              )}
              {downloadError && (
                <StatusMessage tone="error">{downloadError}</StatusMessage>
              )}
              <p className="previews-rail-tip">
                Tip: click a candidate frame below a panel to switch the
                selected frame.
              </p>
            </aside>
          </div>
        </>
      )}

      {confirmRegenerate && (
        <ConfirmDialog
          title="Regenerate previews?"
          confirmLabel="Regenerate previews"
          busyLabel="Regenerating…"
          busy={previewRunning}
          error={previewError}
          onCancel={() => {
            if (!previewRunning) {
              setConfirmRegenerate(false);
            }
          }}
          onConfirm={() => void handleRegenerate()}
        >
          <p>
            This replaces every candidate frame, resets each panel to the
            best-scoring frame, and invalidates the final images. To change the
            number of frames, update <strong>Candidate frames per panel</strong>{" "}
            in Settings first. The video and transcript are kept.
          </p>
          {previewProgress}
        </ConfirmDialog>
      )}
    </section>
  );
}
