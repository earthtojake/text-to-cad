import { useEffect, useMemo, useRef, useSyncExternalStore } from "react";

const emptyCommands = Object.freeze({});
const emptySubscribe = () => () => {};
const getEmptyCommands = () => emptyCommands;

/**
 * The half of a shell renderer's surface that is about its view, not its scene: the CAD service the file is read
 * through, the host's command and preference stores, and the `services` object `useRendererShell` takes. The renderer reads and follows
 * its document itself (`useDocument`); a document no longer there is the load's `gone`, for which it has the view
 * reload (`useDocument`'s `onGone`: `view.reload`), so the file viewer says what became of it.
 *
 * @param {{ view: import("../../file-viewer/types.js").RendererViewProps,
 *   data: import("./prepare.js").PreparedWorkspaceEntry & { services: object } }} options
 */
export function useViewServices({ view, data }) {
  const { client, services } = data;
  const commands = useSyncExternalStore(services.commands?.subscribe || emptySubscribe,
    services.commands?.getSnapshot || getEmptyCommands, getEmptyCommands);
  const preferences = useSyncExternalStore(services.preferences.subscribe, services.preferences.getSnapshot, services.preferences.getSnapshot);
  const modelKey = String(view.file.path || "").trim();
  const shellServices = useMemo(() => ({
    preferences, onPreferenceChange: services.preferences.update, live: services.live,
    captureRequest: commands.captureRequest, acknowledgeCommand: services.commands?.acknowledge
  }), [preferences, services, commands.captureRequest]);
  return { client, modelKey, commands, services: shellServices, acknowledgeCommand: services.commands?.acknowledge };
}

/**
 * What a prompt names the file on screen by (a Quick Edit's reference, a picture's, the library's): its path, at the
 * version of the document drawn (`version`, the load's; the version it was opened at before one is drawn).
 * @param {import("../../file-viewer/types.js").FileMetadata} file @param {string} version
 */
export function useDocumentResource(file, version) {
  return useMemo(() => ({ kind: "workspace-file", path: file.path, revision: String(version || file.revision || "") }),
    [file.path, file.revision, version]);
}

/**
 * A host asking to select a reference in a file that has none is answered, never
 * dropped: unsupported selection requests are consumed without changing the view.
 *
 * @param {ReturnType<typeof useViewServices>} document
 */
export function useDeclinedSelectReference(document) {
  const key = document.commands.selectReference?.key ?? null;
  const declined = useRef(null);
  useEffect(() => {
    if (key === null || declined.current === key) return;
    declined.current = key;
    document.acknowledgeCommand?.("selectReference", key);
  }, [key, document.acknowledgeCommand]);
}
