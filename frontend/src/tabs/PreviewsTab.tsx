import { useEffect, useState } from "react";

import {
  errorText,
  generatePreviews,
  getRenderState,
  renderCut,
  renderDownloadUrl,
  selectCandidate,
  type RenderCut,
  type RenderCutStatus,
  type RenderPanel,
  type RenderState,
} from "../api";
import ConfirmDialog from "../components/ConfirmDialog";

const STATUS_LABELS: Record<RenderCutStatus, string> = {
  incomplete: "Panels incomplete",
  no_preview: "No preview",
  ready: "Ready",
  rendered: "Generated",
};

interface PreviewsTabProps {
  refreshVersion?: number;
}

function selectionKey(cutId: string, panelIndex: number): string {
  return `${cutId}:${panelIndex}`;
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

export default function PreviewsTab({ refreshVersion = 0 }: PreviewsTabProps) {
  const [state, setState] = useState<RenderState | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [confirmRegenerate, setConfirmRegenerate] = useState(false);
  const [generating, setGenerating] = useState<Set<string>>(new Set());
  const [generationErrors, setGenerationErrors] = useState<
    Record<string, string>
  >({});
  const [selectionBusy, setSelectionBusy] = useState<string | null>(null);
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const [activeCutId, setActiveCutId] = useState<string | null>(null);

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
      applyState(await getRenderState(), true);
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

  async function handleGeneratePreviews(): Promise<boolean> {
    setPreviewBusy(true);
    setActionError(null);
    try {
      applyState(await generatePreviews(), true);
      return true;
    } catch (error) {
      setActionError(errorText(error));
      return false;
    } finally {
      setPreviewBusy(false);
    }
  }

  async function handleRegenerate() {
    if (await handleGeneratePreviews()) {
      setConfirmRegenerate(false);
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
    const key = selectionKey(cut.cut_id, panel.panel_index);
    setSelectionBusy(key);
    setActionError(null);
    try {
      applyState(
        await selectCandidate(cut.cut_id, panel.panel_index, next),
      );
    } catch (error) {
      setActionError(errorText(error));
    } finally {
      setSelectionBusy(null);
    }
  }

  async function handleGenerateImages() {
    if (!state) {
      return;
    }
    const targets = state.cuts.filter(
      (cut) => checked[cut.cut_id] && cut.status !== "incomplete",
    );
    if (!targets.length) {
      setActionError("Select at least one cut to generate.");
      return;
    }

    setActionError(null);
    setGenerationErrors({});
    setGenerating(new Set(targets.map((cut) => cut.cut_id)));

    for (const cut of targets) {
      try {
        applyState(await renderCut(cut.cut_id));
        setGenerationErrors((previous) => {
          if (!previous[cut.cut_id]) {
            return previous;
          }
          const next = { ...previous };
          delete next[cut.cut_id];
          return next;
        });
      } catch (error) {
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
  }

  const cuts = state?.cuts ?? [];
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
  const missingPrerequisite = state
    ? !state.video.exists
      ? "Upload and transcribe a video in the Chat tab first."
      : !state.transcript.exists
        ? "Transcribe the video in the Chat tab first."
        : null
    : null;
  const downloadHref = renderedChecked.length
    ? renderDownloadUrl(renderedChecked.map((cut) => cut.cut_id))
    : null;
  const downloadName =
    renderedChecked.length === 1
      ? `${renderedChecked[0].cut_id}.png`
      : "kairo-previews.zip";
  const downloadLabel =
    renderedChecked.length === 1
      ? "Download image"
      : `Download ${renderedChecked.length} images (.zip)`;

  return (
    <section
      className="tab-panel previews-panel"
      aria-labelledby="previews-title"
    >
      <div className="tab-heading">
        <h2 id="previews-title">Previews</h2>
        <p className="muted">
          Pick one candidate frame per panel and generate the 1080x1620 image.
        </p>
      </div>

      {loadError && (
        <div className="banner banner--error" role="alert">
          <p>{loadError}</p>
          <button
            type="button"
            className="secondary"
            onClick={() => void load()}
          >
            Try again
          </button>
        </div>
      )}

      {actionError && !confirmRegenerate && (
        <p className="banner banner--error" role="alert">
          {actionError}
        </p>
      )}

      {loading && !state && <p className="empty-state">Loading previews…</p>}

      {state && !state.panels.exists && (
        <p className="empty-state">
          Confirm the cuts in the Chat tab before generating previews.
        </p>
      )}

      {state && state.panels.exists && cuts.length === 0 && (
        <p className="empty-state">
          No cuts are confirmed yet. Confirm them in the Chat tab first.
        </p>
      )}

      {state && state.panels.exists && cuts.length > 0 && !state.previews.exists && (
        <div className="previews-cta">
          <p>
            The confirmed cuts are ready. Generate candidate frames for every
            panel, then choose the frames you want.
          </p>
          {missingPrerequisite && (
            <p className="field-hint">{missingPrerequisite}</p>
          )}
          {hasIncomplete && (
            <p className="banner banner--error" role="alert">
              One or more cuts have incomplete panels. Fix them in the Chat tab
              before generating previews.
            </p>
          )}
          <button
            type="button"
            onClick={() => void handleGeneratePreviews()}
            disabled={previewBusy || !canGeneratePreviews}
          >
            {previewBusy ? "Generating previews…" : "Generate previews"}
          </button>
        </div>
      )}

      {state && state.previews.exists && (
        <>
          {previewsStale && (
            <div className="previews-banner">
              <p className="banner banner--error" role="alert">
                The confirmed cuts changed. Generate the previews again; the
                current frame choices will be replaced.
              </p>
              <button
                type="button"
                onClick={() => void handleGeneratePreviews()}
                disabled={previewBusy || !canGeneratePreviews}
              >
                {previewBusy ? "Generating…" : "Generate previews"}
              </button>
            </div>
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
                        {generationErrors[cut.cut_id] && (
                          <span className="previews-cut-error">
                            {generationErrors[cut.cut_id]}
                          </span>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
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
                        const busy =
                          selectionBusy ===
                          selectionKey(activeCut.cut_id, panel.panel_index);
                        const canShift =
                          panel.candidates.length > 1 &&
                          !busy &&
                          !previewsStale &&
                          !isGenerating &&
                          !previewBusy;
                        return (
                          <article
                            className="preview-card"
                            key={panel.panel_index}
                          >
                            {candidate ? (
                              <img
                                src={candidate.image}
                                alt={`${activeCut.cut_id} panel ${panel.panel_index}, frame ${selected + 1}`}
                                loading="lazy"
                              />
                            ) : (
                              <div className="preview-placeholder">
                                No frame
                              </div>
                            )}
                            <p className="preview-caption">{panel.text}</p>
                            {panel.candidates.length > 0 && (
                              <span className="preview-counter">
                                {selected + 1}/{panel.candidates.length}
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
                              ‹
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
                              ›
                            </button>
                          </article>
                        );
                      })}
                    </div>
                  )}

                  <div className="previews-actions">
                    <div className="previews-action-row">
                      <button
                        type="button"
                        onClick={() => void handleGenerateImages()}
                        disabled={
                          !checkedCuts.length ||
                          isGenerating ||
                          previewBusy ||
                          previewsStale ||
                          hasIncomplete
                        }
                      >
                        {isGenerating ? "Generating images…" : "Generate images"}
                      </button>
                      {!previewsStale && (
                        <button
                          type="button"
                          className="secondary"
                          onClick={() => {
                            setActionError(null);
                            setConfirmRegenerate(true);
                          }}
                          disabled={
                            previewBusy || isGenerating || !canGeneratePreviews
                          }
                          title="Uses Candidate frames per panel from Settings."
                        >
                          Regenerate previews
                        </button>
                      )}
                      {downloadHref && (
                        <a
                          className="previews-download"
                          href={downloadHref}
                          download={downloadName}
                        >
                          {downloadLabel}
                        </a>
                      )}
                    </div>
                    <p className="field-hint">
                      {checkedCuts.length} of {cuts.length} cuts selected
                      {renderedChecked.length
                        ? ` · ${renderedChecked.length} generated`
                        : ""}
                    </p>
                  </div>
                </>
              ) : (
                <p className="empty-state">Select a cut to preview its panels.</p>
              )}
            </div>
          </div>
        </>
      )}

      {confirmRegenerate && (
        <ConfirmDialog
          title="Regenerate previews?"
          confirmLabel="Regenerate previews"
          busyLabel="Regenerating…"
          busy={previewBusy}
          error={actionError}
          onCancel={() => {
            if (!previewBusy) {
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
        </ConfirmDialog>
      )}
    </section>
  );
}
