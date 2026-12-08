import { useEffect, useMemo, useState } from "react";
import { unavailablePromptContext } from "@cad/core/prompt";
import { FileViewer, defineFileRenderer } from "../index.js";
import { UpdateButton, updateAlert } from "../../update/index.js";
import { viewerLinks } from "../navigation/links.js";
import { hostAlertSlot } from "../../cad-viewer/hostAlert.js";
import { english } from "../../i18n/index.js";
import { ModelLibrary, type LibraryModel } from "../../library/index.js";
import type { FileActions, FileEntry, FileMetadata, FileRendererProps, FileSource, FileViewerState, JsonValue } from "../types.js";

const events: string[] = [];
// Every file the viewer asked its host to show: the host contract under test.
const opened: string[] = [];
const rendererCallbacks = new Map<string, FileRendererProps<string>>();
const cleanupWrites = new Map<string, JsonValue>();
// How often each source's renderer rendered: FileViewer must not re-render it for its own chrome.
const renders: Record<string, number> = {};
let mounts = 0;
const FOLDER = "/work";

/**
 * A disk of text files by absolute path, the same paths in every source and each source's own
 * words in them, so a write that lands in the wrong source shows. The source states, lists and
 * searches; the renderer reads a file's text as it prepares it (`read`).
 */
function memorySource(id: string) {
  const files = new Map<string, string>(["notes", "next", "slow"].map(name => [`${FOLDER}/${name}.txt`, `${id} ${name}`]));
  const metadata = (path: string): FileMetadata => ({ path, name: path.split("/").pop()!, kind: "file", extension: "txt", size: 20, mediaType: "text", revision: files.get(path) });
  const source: FileSource = {
    id,
    stat: async (path) => { if (!files.has(path)) throw new Error(`File does not exist: ${path}`); return metadata(path); },
    // One folder: the folders and files directly in it.
    list: async (directory) => {
      const prefix = directory.endsWith("/") ? directory : `${directory}/`;
      const entries = new Map<string, FileEntry>();
      for (const path of [...files.keys()].filter(path => path.startsWith(prefix)).sort()) {
        const [name, ...below] = path.slice(prefix.length).split("/");
        entries.set(name, { path: `${prefix}${name}`, name, kind: below.length ? "directory" : "file" });
      }
      return [...entries.values()].sort((left, right) => (left.kind === right.kind ? 0 : left.kind === "directory" ? -1 : 1));
    },
    search: async (directory, query) => ({ paths: [...files.keys()].filter(path => path.startsWith(`${directory}/`) && path.includes(query)).sort(), truncated: false }),
  };
  const read = async (path: string, signal: AbortSignal) => {
    if (path.endsWith("/slow.txt")) await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(resolve, 200);
      signal.addEventListener("abort", () => { clearTimeout(timer); events.push(`${id}:aborted`); reject(signal.reason); }, { once: true });
    });
    signal.throwIfAborted();
    return files.get(path)!;
  };
  const actions: FileActions = { perform: { "copy-path": async (entry) => { events.push(`copy:${entry.path}`); } } };
  return { source, actions, files, read };
}
const a = memorySource("root-a"), b = memorySource("root-b");
const sources = { "root-a": a, "root-b": b } as const;
function InMemoryRenderer(props: FileRendererProps<string>) {
  const { data } = props;
  const [mount] = useState(() => (mounts += 1));
  rendererCallbacks.set(props.source.id, props);
  renders[props.source.id] = (renders[props.source.id] ?? 0) + 1;
  useEffect(() => () => {
    const state = cleanupWrites.get(`${props.source.id}:${props.file.path}`);
    if (state) props.onStateChange(state);
  }, [props.source.id, props.file.path, props.onStateChange]);
  return <div>
    <output data-testid="payload">{data}</output>
    <span data-testid="mount">{mount}</span>
  </div>;
}
const renderer = defineFileRenderer({
  id: "in-memory", priority: 100, matches: (file) => file.mediaType === "text",
  load: async () => ({ default: InMemoryRenderer }),
  prepare: async ({ file, source, signal }) => ({ data: await sources[source.id as keyof typeof sources].read(file.path, signal),
    dispose: () => { events.push(`${source.id}:${file.path}:disposed`); } }),
});
const renderers = [renderer];
// The host's home (`harness.open(null)`): a library of two models and Open, its controls in the navbar on the grid's column.
const shelf: LibraryModel[] = ["bracket.step", "plate.step"].map(name => ({ path: `${FOLDER}/${name}`, name, folder: FOLDER, opened: 1,
  updated: 1, created: 1, pinned: false, missing: false, thumbnail: null, pictured: null }));
const presentation = { home: <ModelLibrary library={{ list: async () => shelf, change: async () => shelf, thumbnail: async () => null,
  open: async () => {}, pick: async () => {} }} /> };
const clipboard = { writeText: async () => {}, writeImage: async () => {} };
function host(root: ReturnType<typeof memorySource>, openFile: (path: string) => void) {
  return { files: root.source, fileActions: root.actions, clipboard, promptContext: unavailablePromptContext, environment: { colorScheme: "light" as const }, navigation: { openFile } };
}
/** The page both the browser spec and the jsdom tests drive: one host, a second on request; `window.harness` is its handle. */
export function App() {
  const [file, setFile] = useState<string | null>(`${FOLDER}/notes.txt`);
  const [root, setRoot] = useState(a);
  const [second, setSecond] = useState(false);
  const [state, setState] = useState<FileViewerState>({});
  const [otherState, setOtherState] = useState<FileViewerState>({});
  // A viewer drawn out of sight at a library picture's size, as `OffscreenPicture.tsx` draws one: its layout pinned
  // (`"pinned"`, as it is), or measured (`"measured"`, a viewer that forgot to pin it), or none.
  const [picture, setPicture] = useState<"none" | "pinned" | "measured">("none");
  const [pictureState, setPictureState] = useState<FileViewerState>({});
  // The host's update button, as a host hands it: none, offered (its click shows the ring), the server restarting
  // (the spinner), as `useUpdate` does; and an update that failed, as the viewer's alert (`CadViewer`'s `alert`), on
  // screen or put away.
  const [update, setUpdate] = useState<"none" | "behind" | "working" | "restarting" | "failed" | "put away">("none");
  // The host's links and the person's community choices (`harness.community(true)`): the navbar's Donate, Discord and
  // Settings, as an app hands them.
  const [community, setCommunity] = useState(false);
  Object.assign(window, { harness: { a, b, events, opened, rendererCallbacks, renders, cleanupWrites, state, open: setFile,
    setRoot: (id: string) => { setRoot(id === "root-b" ? b : a); }, second: setSecond, picture: setPicture, update: setUpdate, community: setCommunity } });
  const updateButton = update === "none" ? null : <UpdateButton
    state={{ version: "0.9.0", latest: "0.9.1", state: update === "failed" || update === "put away" ? "failed" : "idle" }}
    phase={update === "restarting" ? { phase: "restarting" } : update === "working" ? { phase: "working", done: 0, total: 3 } : { phase: "idle" }}
    onUpdate={() => { events.push("update"); if (update === "behind") setUpdate("working"); }} />;
  const updateFailed = update === "failed" || update === "put away" ? hostAlertSlot({
    alert: updateAlert({ cause: "in_use", at: 1, log: "/state/auto-update.log" }, "0.9.1", english), dismissed: update === "put away",
    onDismiss: () => { events.push("dismiss"); setUpdate("put away"); }, onReopen: () => { events.push("reopen"); setUpdate("failed"); },
    onRetry: () => events.push("update") }) : null;
  // A host is made once for its source, as an app makes it (FileViewer's props are compared by identity).
  const primaryHost = useMemo(() => ({ ...host(root, (path) => { opened.push(path); setFile(path); }),
    ...(community ? { links: viewerLinks({ version: "0.9.0" }), community: { donate: { value: true, onChange() {} }, discord: { value: true, onChange() {} },
      discordOpened: { value: false, onChange() {} } } } : null) }), [root, community]);
  return <div style={{ width: "1000px", height: "650px" }}>
    <section data-testid="primary" style={{ height: "400px", display: "flex", flexDirection: "column" }}>
      {/* A host that shows one file at a time: a pick moves this view to the file. */}
      <FileViewer file={file} host={primaryHost} renderers={renderers} state={state} onStateChange={setState} update={updateButton} alert={updateFailed}
        presentation={presentation} />
    </section>
    {second ? <section data-testid="secondary" style={{ height: "240px" }}><FileViewer file={`${FOLDER}/notes.txt`} host={host(b, () => {})} renderers={renderers} state={otherState} onStateChange={setOtherState} /></section> : null}
    {picture === "none" ? null : <div aria-hidden="true" data-offscreen-picture="" data-testid="picture"
      style={{ position: "fixed", left: 0, top: 0, width: 480, height: 360, opacity: 0, pointerEvents: "none", zIndex: -1, overflow: "hidden" }}>
      <FileViewer file={`${FOLDER}/notes.txt`} host={host(b, () => {})} renderers={renderers} state={pictureState} onStateChange={setPictureState}
        layout={picture === "pinned" ? "mobile" : undefined} />
    </div>}
  </div>;
}
