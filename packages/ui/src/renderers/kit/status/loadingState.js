import { isProgressEvent, progressFraction, progressKey } from "./progressEvent.js";

// A stage reports a real fraction (`done` of a `total` above zero) or nothing.
function stageFraction(progress) {
  return progressFraction(progress);
}

// A file cad is importing: the compile that reads its bytes, whose phases cad labels
// as importing. The word a CAD user knows from opening a file anywhere else.
function importing(hint) {
  return /\bcompil|\bimport/.test(hint);
}

// Internal phases stay diagnostic data. The screen describes the user's wait. "Reading model" is
// only ever an actual read of a model the store holds; a wait with nothing more specific to say is
// "Opening model". A progress event (`progressEvent.js`: a stage of the engine's vocabulary, as the
// page's own read of a file says it) is named by its key, `progress.<kind>.<stage>`,
// which the screen says in the view's language (`statusLabels.js`), with its count where it has one.
export function loadingProgress(progress, { finding = false, preparing = false } = {}) {
  if (!finding && !preparing && isProgressEvent(progress)) {
    const frame = stageFraction(progress);
    return { label: progressKey(progress), detail: String(progress.detail || ""), counts: frame.counts, percent: frame.percent,
      connectionLost: progress.connectionLost || null, ...(typeof progress.stop === "function" ? { stop: progress.stop } : {}),
      ...(progress.nearMemory ? { nearMemory: true } : {}) };
  }
  const phase = String(progress?.phase || "").toLowerCase();
  const hint = `${phase} ${progress?.label || ""}`.toLowerCase();
  const label = finding ? "Finding file"
    : preparing ? "Preparing view"
    : /catalog|metadata|finding/.test(hint) ? "Finding file"
    : importing(hint) ? "Importing model"
    // cad is meshing parts the store did not hold (a cold open); a warm open only reads them.
    : phase === "meshing" ? "Meshing parts"
    : phase === "read" ? "Reading model"
    : /geometry|mesh|surface|tessellat/.test(hint) ? "Loading geometry"
    : /view|finaliz|writing|saving|saved|module|building assembly/.test(hint) ? "Preparing view"
    : "Opening model";
  const frame = stageFraction(progress);
  return {
    label,
    detail: String(progress?.detail || ""),
    // A long read the person may stop (the page's own reader's), offered with how long it has run.
    ...(typeof progress?.stop === "function" ? { stop: progress.stop } : {}),
    ...(progress?.nearMemory ? { nearMemory: true } : {}),
    counts: !finding && !preparing ? frame.counts : "",
    percent: !finding && !preparing && frame.determinate ? frame.percent : null,
    connectionLost: progress?.connectionLost || null,
  };
}

// The view's wait is its own: a read of the file, the first (nothing on screen yet) or a newer version's (the model on
// screen kept meanwhile).
export function viewerLoadingState({
  busy = false, previousView = false,
  error = null, progress = null,
  finding = false, preparing = false,
} = {}) {
  const failed = error && (typeof error === "string" || error.severity !== "warning" || error.blocking === true);
  const active = !failed && busy;
  return {
    opening: active && !previousView,
    updating: active && previousView,
    busy: active,
    progress: loadingProgress(progress, { finding, preparing }),
  };
}
