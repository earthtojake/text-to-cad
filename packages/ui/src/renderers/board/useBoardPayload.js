import { english } from "@cad/ui/i18n";
/**
 * The board on screen: its plot, made in the page from its project's files (`client.kicadDocument`'s `plot`: the
 * board and the `.kicad_pro` beside it, which the page's KiCad reader plots in a Worker, `@cad/core`'s
 * `lib/kicad`), laid out. No host is asked for a plot.
 *
 * `layoutPlot` validates the payload and lays it out; the board's index rides beside it. That is the whole of this
 * renderer's input. Where the files can change (an engine's), their next version is waited on (`useNextVersion`), so
 * the board is plotted again when its file or its project file changes.
 */
import { useEffect, useMemo, useState } from "react";
import { PLOT_SCHEMA_VERSION, layoutPlot } from "@cad/core/lib/plot2d/index.js";
import { kicadPlotFailure } from "@cad/core/lib/kicad/plotWorkerClient.js";
import { failureAlert } from "../kit/status/loadAlerts.js";
import { useNextVersion } from "../kit/status/useNextVersion.js";

/** A payload from a server that does not agree with this build about the shape. */
class BoardSchemaError extends Error {
  constructor(received) {
    super(
      `The viewer received a board payload at schemaVersion ${JSON.stringify(received)}, but this `
      + `build of the app reads version ${PLOT_SCHEMA_VERSION}.`
    );
    this.name = "BoardSchemaError";
    this.received = received;
  }
}

/**
 * Load and lay out one board. A newer revision of the same file is read behind the board on
 * screen: `loading` is a board with nothing to show yet, and `updating` the next revision of the
 * one shown, which stays until it arrives — or, if that revision will not read, stays with the
 * error beside it.
 *
 * @param {{ client: import("@cad/core/client").CadWorkspaceService, file: string, revision?: string }} options
 * @returns {{ plot: { layout: object, board: object|null }|null, error: unknown, loading: boolean, updating: boolean }}
 */
export function useBoardPayload({ client, file, revision = "" }) {
  const [state, setState] = useState(() => ({ key: "", file: "", plot: null, error: null, loading: true, source: null, version: "" }));
  // The board's files' next version, where they can change: heard, the board is plotted again.
  const heard = useNextVersion(state.file === file ? state.source : null, state.file === file ? state.version : "");
  const key = useMemo(() => JSON.stringify([file, revision, heard]), [file, revision, heard]);
  useEffect(() => {
    if (!file) {
      setState({ key, file, plot: null, error: new Error("This board has no file to read."), loading: false, source: null, version: "" });
      return undefined;
    }
    const controller = new AbortController();
    const { signal } = controller;
    let live = true;
    const shown = (previous) => (previous.file === file ? previous.plot : null);
    setState((previous) => (previous.key === key ? previous : { ...previous, key, file, plot: shown(previous), error: null, loading: true }));
    // Plotted in the page from the board's files (`kicadDocument`); a client with none answers the payload itself.
    let source = null;
    const plotted = typeof client.kicadDocument === "function"
      ? client.kicadDocument(file, { signal }).then((found) => { source = found; return found.plot({ signal }); })
      : client.plotPayload(file, { signal }).then(payload => ({ payload, version: "" }));
    plotted
      .then(({ payload, version }) => {
        if (payload?.schemaVersion !== PLOT_SCHEMA_VERSION) {
          throw new BoardSchemaError(payload?.schemaVersion);
        }
        // The board's index rides beside its picture: what its parts, pads and nets are, and where.
        return { plot: { layout: layoutPlot(payload), board: payload.board ?? null }, version, source };
      })
      .then(({ plot, version }) => { if (live) setState({ key, file, plot, error: null, loading: false, source, version }); })
      .catch((error) => {
        if (!live || signal.aborted) return;
        // The version that would not plot (the reader's refusal names it) is waited past: the next is read once it comes.
        setState((previous) => ({ ...previous, key, file, plot: shown(previous), error, loading: false,
          source: source || previous.source, version: error?.version || heard || previous.version }));
      });
    return () => { live = false; controller.abort(); };
  }, [client, file, key]);
  const current = state.key === key;
  const plot = current || state.file === file ? state.plot : null;
  const pending = !current || state.loading;
  return { plot, error: current ? state.error : null, loading: pending && !plot, updating: pending && Boolean(plot) };
}

/**
 * The alert for a board that would not load, in the viewer's actionable shape: one heading, an
 * explanation with the server's own sentence — an unreadable board says why — and the next step.
 *
 * @param {string} modelKey
 * @param {any} error
 */
export function boardLoadAlert(modelKey, error, t = english) {
  if (!error) {
    return null;
  }
  if (error instanceof BoardSchemaError || error?.name === "BoardSchemaError") {
    return {
      severity: "error", kind: "version", summary: t("alert.schema.summary"),
      title: t("board.text.this_app_and_the_server_disagree_about_boards"),
      message: error.message,
      recovery: t("alert.schema.recovery"),
      details: `File: ${modelKey}\nOperation: plotting\n${error.message}`,
      reload: true
    };
  }
  return failureAlert(modelKey, error?.message || error, kicadPlotFailure(error), false, t);
}
