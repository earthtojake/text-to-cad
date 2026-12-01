import { useCallback, useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import { isDocumentId } from "@cad/core/lib/cadRefs.js";

const emptyCommands = Object.freeze({});
const emptySubscribe = () => () => {};
const getEmptyCommands = () => emptyCommands;
const fileKey = entry => String(entry?.file || "").trim();

/**
 * The half of a shell renderer's surface that is about its workspace, not its
 * scene: the live catalog entry of the prepared file, the host's command and
 * preference stores, the prompt resource, and the `services` object
 * `useRendererShell` takes. A renderer loads its scene from `entry` and hands
 * the rest on. `reopen()` is what a document no longer there asks of its host (`useDocument`'s `onGone`), once: the
 * catalog read again, then the view reloaded, so the file viewer says what became of its file.
 *
 * @param {{ view: import("../../file-viewer/types.js").RendererViewProps,
 *   data: import("./prepare.js").PreparedWorkspaceEntry & { services: object } }} options
 */
export function useWorkspaceDocument({ view, data }) {
  const { client, entry, services } = data;
  const commands = useSyncExternalStore(services.commands?.subscribe || emptySubscribe,
    services.commands?.getSnapshot || getEmptyCommands, getEmptyCommands);
  const preferences = useSyncExternalStore(services.preferences.subscribe, services.preferences.getSnapshot, services.preferences.getSnapshot);
  // The catalog is live: a rewritten file arrives as the same entry with a new hash.
  const catalog = useSyncExternalStore(client.subscribe, client.getSnapshot, client.getSnapshot);
  const modelKey = fileKey(entry);
  // The live row is the same document's: joined by its id, however its path was spelled.
  const liveEntry = catalog.entries.find(item => (entry?.id ? item.id === entry.id : fileKey(item) === modelKey)) || entry;
  const resource = useMemo(() => ({
    // A document the engine holds by its id alone (a model's) is referenced by that id.
    kind: isDocumentId(view.file.path) ? "cad-model" : "workspace-file", path: view.file.path,
    revision: String(liveEntry?.documentHash || liveEntry?.hash || view.file.revision || "")
  }), [view.file.path, view.file.revision, liveEntry?.documentHash, liveEntry?.hash]);
  const shellServices = useMemo(() => ({
    preferences, onPreferenceChange: services.preferences.update, live: services.live,
    captureRequest: commands.captureRequest, acknowledgeCommand: services.commands?.acknowledge
  }), [preferences, services, commands.captureRequest]);
  const reopened = useRef(false);
  const { reload, file } = view;
  const reopen = useCallback(() => {
    if (reopened.current) return;
    reopened.current = true;
    void Promise.resolve(client?.refresh?.({ file: file.path })).catch(() => {}).finally(() => reload());
  }, [client, file.path, reload]);
  return { client, entry: liveEntry, modelKey, resource, commands, services: shellServices,
    acknowledgeCommand: services.commands?.acknowledge, catalogError: catalog.error, reopen };
}

/**
 * A host asking to select a reference in a file that has none is answered, never
 * dropped: unsupported selection requests are consumed without changing the view.
 *
 * @param {ReturnType<typeof useWorkspaceDocument>} document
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
