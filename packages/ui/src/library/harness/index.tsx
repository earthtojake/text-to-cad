import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { FileViewer } from "../../file-viewer/index.js";
import { viewerLinks } from "../../file-viewer/navigation/links.js";
import { testHost } from "../../host/testing/host.js";
import { english } from "../../i18n/index.js";
import type { HomeLocation, NavigationTarget } from "../../host/types.js";
import type { HomeProject, HomeRead, HomeRow } from "@cad/core/client";
import { ModelLibrary } from "../ModelLibrary.js";
import { fakeWorkspace } from "../../host/testing/workspace.js";

// The home under the viewer's navbar, as a host shows it, for the home's browser spec (`ModelLibrary.browser.test.mjs`)
// and for a look at the page: a few documents in no project and three projects: gearbox, a tree of folders; an empty one;
// and one whose folder is gone. Each place is answered as the engine's home answers it (`GET /api/home?place=`), its rows
// the engine's: a project's folder its subfolders that hold a file somewhere below, then its files; with words, every
// file below it that holds them all. gearbox holds an engineer's other files too (a datasheet, a script,
// notes, another tool's native file, a file of an unknown kind and one with no extension): files the viewer does not open,
// listed with the rest and opened in the computer's apps (`fileActions`: Open in's apps as a CAD host answers them).
// The page's address chooses what is on screen: `?place=pinned|<project id>` the place (Starred, or a project; `&path=` a folder
// of a project), `?from=<name>` the document just left, `?layout=list`, `?links=0` a host with no addresses,
// `?scheme=dark`, `?width=<px>` the home's width (the window's without it), `?panel=<json>` the sidebar as a host kept
// it (`{"open":false,"width":320}`), `?state=empty` a library with nothing in it yet (the welcome), `?state=reading` one
// whose list never answers (the placeholders), `?state=failing` one whose documents do not open (the error's line),
// `?state=partial` a host that lists only part of each folder, `?actions=0` a host that can do nothing with a file,
// `?recents=many` six more of gearbox's files below its top opened lately (its Recent then holds more than a row),
// `?chooser=one` a host whose computer has one chooser of a file or a folder (a Mac's), so Import is one button.
// The choosers Import asked the host for (`file`, `folder`, `any`; each answers as if cancelled) are on
// `window.homeChoosers`. What the home asked its host to open in an app is on `window.homeOpenedIn`. What the home asks its host to keep of the sidebar is on `window.homePanel`, as
// written, the links it asked its host to open on `window.homeOpened`, and the folders it asked for on
// `window.homeFolders`.
const params = new URLSearchParams(location.search);
const state = params.get("state");
const HOUR = 3600, NOW = Date.now() / 1000;
const ROOT = "/home/me/work/gearbox";
const KINDS: Record<string, string> = { xbf: "xbf", step: "step", dxf: "dxf", stl: "stl", glb: "glb", urdf: "urdf" };
const row = (path: string, index: number, extra: Partial<HomeRow> = {}): HomeRow => {
  const name = path.split("/").pop()!;
  return { id: `id-${name}`, kind: KINDS[name.split(".").pop()!] ?? null, name, path,
    project: path.startsWith(`${ROOT}/`) ? { id: "gearbox", path: path.slice(ROOT.length + 1) } : null, folder: false, gone: false, version: "v1",
    size: 1, opened: NOW - (index + 1) * HOUR, updated: NOW - (index + 3) * HOUR, starred: false, picture: null, parts: null, ...extra };
};
// gearbox's files, by their path below its root; a file no page opened has no opened time.
const TREE: HomeRow[] = [
  row(`${ROOT}/gearbox.xbf`, 0, { parts: 14 }), row(`${ROOT}/spur_gear.xbf`, 1, { parts: 1 }),
  row(`${ROOT}/housing/v3/housing.xbf`, 2, { starred: true, parts: 3 }), row(`${ROOT}/housing/v3/lid.step`, 3, { opened: null }),
  row(`${ROOT}/housing/v3/drawings/housing-plan.dxf`, 4, { opened: null }),
  row(`${ROOT}/housing/v2/housing.xbf`, 5, { opened: null }),
  row(`${ROOT}/exports/housing.step`, 6),
  ...Array.from({ length: 9 }, (_, index) => row(`${ROOT}/dxf/plate_${index}.dxf`, index + 7, { opened: null })),
];
// The files of gearbox the viewer does not open, as a CAD host lists them: no document kind, no picture, never opened.
const other = (path: string, index: number) => row(path, index, { opened: null });
TREE.push(other(`${ROOT}/bearing-6204-datasheet.pdf`, 21), other(`${ROOT}/build.py`, 22), other(`${ROOT}/NOTES.md`, 23),
  other(`${ROOT}/gearbox.f3d`, 24), other(`${ROOT}/tolerances.dat`, 25), other(`${ROOT}/Makefile`, 26), other(`${ROOT}/housing/v3/run.sh`, 27));
// Open in's apps for a file that is no document: one target, the file itself; none and no default handler for a program.
const APPS: Record<string, { id: string; name: string }[]> = { pdf: [{ id: "okular", name: "Okular" }], py: [{ id: "vscode", name: "VS Code" }, { id: "pycharm", name: "PyCharm" }],
  md: [{ id: "vscode", name: "VS Code" }], f3d: [], xbf: [{ id: "vscode", name: "VS Code" }], step: [{ id: "freecad", name: "FreeCAD" }] };
// The files the OS's own handler is never started on: a script (a model's too), and anything that could be a program.
const NO_DEFAULT = new Set(["py", "sh", "xbf"]);
const fileActions = params.get("actions") === "0" ? undefined : {
  platform: "linux" as const,
  perform: { "copy-path": () => {}, reveal: () => {}, "copy-link": () => {} },
  apps: async (entry: { path: string }) => {
    const name = entry.path.split("/").pop()!, extension = name.includes(".") ? name.split(".").pop()! : "";
    return { targets: [{ target: "source", kind: "file", name, present: true, apps: APPS[extension] ?? [], ...(NO_DEFAULT.has(extension) ? { default: false } : null) }], fileManager: "file manager" };
  },
  openApp: (entry: { path: string }, target: string, app: string) => { const page = window as unknown as { homeOpenedIn?: unknown[] }; (page.homeOpenedIn ??= []).push({ path: entry.path, target, app }); },
};
// Folders whose names are long, for a look at a deep path in the heading.
TREE.push(row(`${ROOT}/housing/v3/drawings/assembly instructions for the second production batch/step 01 exploded view.dxf`, 20, { opened: null }));
const PROJECTS: HomeProject[] = [
  { id: "gearbox", name: "gearbox", root: ROOT, created: null, opened: NOW, missing: false },
  { id: "bare", name: "bare", root: "/home/me/work/bare", created: null, opened: NOW - 30 * HOUR, missing: false },
  { id: "lamp", name: "lamp", root: "/home/me/work/lamp", created: null, opened: NOW - 90 * HOUR, missing: true },
];
const asked: unknown[] = ((window as unknown as { homeFolders?: unknown[] }).homeFolders = []);
const collator = new Intl.Collator("en", { numeric: true });
/** One folder of a project, or a search below it, as the engine's read of its place answers it. */
async function folder(project: string, { path = "", q = "" }: { path?: string; q?: string }) {
  asked.push({ project, path, q });
  const found = PROJECTS.find(entry => entry.id === project);
  if (!found) throw new Error(`no project ${project}`);
  const files = project === "gearbox" ? TREE : [];
  const base = path ? `${found.root}/${path}` : found.root;
  if (path && !files.some(file => file.path.startsWith(`${base}/`))) throw new Error(`no folder ${path} in ${found.name}`);
  const below = files.filter(file => file.path.startsWith(`${base}/`)).map(file => ({ file, rest: file.path.slice(base.length + 1) }));
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length) {
    const documents = below.filter(({ rest }) => words.every(word => rest.toLowerCase().includes(word))).map(({ file }) => file);
    return { rows: documents, truncated: false };
  }
  const names = [...new Set(below.filter(({ rest }) => rest.includes("/")).map(({ rest }) => rest.split("/")[0]))].sort(collator.compare);
  const folders = names.map(name => ({ ...row(`${base}/${name}`, 0), id: `folder-${path ? `${path}/${name}` : name}`, kind: null, folder: true,
    version: null, size: null, opened: null, updated: null, project: { id: found.id, path: path ? `${path}/${name}` : name } }));
  return { rows: [...folders, ...below.filter(({ rest }) => !rest.includes("/")).map(({ file }) => file).sort((a, b) => collator.compare(a.name, b.name))],
    truncated: state === "partial" };
}
// gearbox's recents: housing/v3/housing.xbf and exports/housing.step below its top, gearbox.xbf at it; with
// `?recents=many`, six of its dxf plates too, opened in the last hours.
const MORE = params.get("recents") === "many" ? TREE.slice(7, 13).map((entry, index) => ({ ...entry, opened: NOW - (index + 0.5) * HOUR })) : [];
// `?picture=4x3`: every recent keeps a picture taken before pictures were 3:2, 640 × 480 and solid red, edge to edge.
const OLD_PICTURE = params.get("picture") === "4x3";
const oldPicture = () => { const canvas = document.createElement("canvas"); canvas.width = 640; canvas.height = 480;
  const context = canvas.getContext("2d")!; context.fillStyle = "#ff0000"; context.fillRect(0, 0, 640, 480); return canvas.toDataURL("image/png"); };
const RECENTS = [TREE[2], TREE[0], TREE[6], ...MORE, ...["bracket.step", "hinge.step", "layered.dxf", "arm.urdf", "pair.glb"]
  .map((name, index) => row(`/home/me/parts/${name}`, index + 3, { starred: index === 0 }))]
  .map(entry => OLD_PICTURE ? { ...entry, picture: "old" } : entry);
const never = new Promise<never>(() => {});
const chose = (chooser: "file" | "folder" | "any") => { const page = window as unknown as { homeChoosers?: string[] }; (page.homeChoosers ??= []).push(chooser); return null; };
// The engine's home over these: each place one read; a project's top folder leads with the library's files below it.
const projects = () => (state === "empty" ? [] : PROJECTS);
async function read(place: string, q: string): Promise<HomeRead> {
  if (state === "reading") return never;
  const recent = state === "empty" ? [] : RECENTS;
  const answer = (rows: HomeRow[], more: Partial<HomeRead> = {}): HomeRead =>
    ({ place, q: q || null, rows, recent: [], projects: projects(), truncated: false, revision: q ? null : "r1", ...more });
  if (place === "recents") return answer(recent);
  if (place === "starred") return answer(recent.filter(entry => entry.starred));
  if (place === "projects") return answer([]);
  const [, project, ...below] = place.split("/");
  const { rows, truncated } = await folder(project, { path: below.join("/"), q });
  const top = PROJECTS.find(entry => entry.id === project);
  const leads = !q && !below.length && top ? recent.filter(entry => entry.project?.id === project && entry.project.path.includes("/"))
    .sort((a, b) => Math.max(b.opened ?? 0, b.updated ?? 0) - Math.max(a.opened ?? 0, a.updated ?? 0)) : [];
  return answer(rows, { recent: leads, truncated });
}
const workspace = fakeWorkspace({ read, features: { computer: { pick: true, pickAny: params.get("chooser") === "one" } },
  picture: async () => OLD_PICTURE ? oldPicture() : null, pick: async what => chose(what) });
const open = async () => { if (state === "failing") throw new Error("The file could not be opened."); };
// A host with addresses: a document's page by its id, a place's on the home.
const navigation = params.get("links") === "0" ? undefined : {
  hrefOf: (target: NavigationTarget) => "document" in target ? (target.document.startsWith("/") ? null : `/${target.document}`)
    : target.home.view === "project" ? `/?place=${target.home.project}${target.home.path ? `&path=${encodeURIComponent(target.home.path)}` : ""}`
      : `/?place=${target.home.view}`,
  openBeside: { kind: "tab" as const, open() {} },
};
const named = params.get("place");
const start: HomeLocation = !named || named === "recents" ? { view: "recents" } : named === "pinned" ? { view: named }
  : { view: "project", project: named, ...(params.get("path") ? { path: params.get("path")! } : {}) };
const scheme = params.get("scheme") === "dark" ? "dark" as const : "light" as const;
// The way home (the navbar's logo): Recents, shown in place; a link where the host has addresses.
let showPlace: (place: HomeLocation) => void = () => {};
const host = testHost({ navigation: { openFile() {}, home: () => showPlace({ view: "recents" }), ...(navigation ? { hrefOf: navigation.hrefOf } : null) },
  environment: { colorScheme: scheme, platform: "linux" },
  // Its links, followed the host's way: what was opened is on `window.homeOpened`, and the page goes nowhere.
  links: viewerLinks({ version: "0.7.4", github: "https://github.com/example/cad", discord: "https://discord.gg/example",
    open: async url => { const page = window as unknown as { homeOpened?: string[] }; (page.homeOpened ??= []).push(url); } }),
  // Where a report goes (Send feedback): nowhere, an id answered.
  feedback: { send: async () => ({ id: "3f2a9c1e-0000-4000-8000-000000000000" }) } });
const keptPanel = (() => { try { return JSON.parse(params.get("panel") ?? "null") as object | null; } catch { return null; } })();

function Home() {
  const [place, setPlace] = useState(start);
  const [layout, setLayout] = useState<"grid" | "list">(params.get("layout") === "list" ? "list" : "grid");
  const [sort, setSort] = useState<"activity" | "name" | "viewed" | "edited">("activity");
  const from = params.get("from");
  showPlace = setPlace;
  return <ModelLibrary workspace={workspace} onOpen={open} fileActions={fileActions} layout={layout} onLayoutChange={setLayout} sort={sort} onSortChange={setSort}
    place={place} onPlaceChange={setPlace} navigation={navigation} from={from ? { path: `/elsewhere/${from}`, id: `id-${from}`, name: from } : null} onBack={() => {}}
    panel={keptPanel} onPanelChange={panel => { (window as unknown as { homePanel?: object }).homePanel = panel; }} />;
}

// The person's settings, as a host hands them to Settings (the navbar's cog); the theme on the document,
// as a page's shell puts it there (`useAppearance`), so a choice in Settings shows at once.
function Page() {
  const [theme, setTheme] = useState<"system" | "light" | "dark">("system");
  const [telemetry, setTelemetry] = useState(false);
  useEffect(() => { document.documentElement.classList.toggle("dark", (theme === "system" ? scheme : theme) === "dark"); }, [theme]);
  return <FileViewer file={null} host={host} renderers={[]} state={{}} onStateChange={() => {}} presentation={{ home: <Home /> }}
    colorScheme={{ preference: theme, onPreferenceChange: setTheme }}
    appSettings={[{ id: "analytics", label: english("consent.shareUsage"), checked: telemetry, onCheckedChange: setTelemetry }]} />;
}

const width = Number(params.get("width")) || 0;
createRoot(document.getElementById("root")!).render(<div className={scheme === "dark" ? "dark" : undefined} data-testid="home"
  style={{ display: "flex", flexDirection: "column", width: width ? `${width}px` : "100vw", height: "100vh" }}>
  <Page />
</div>);
