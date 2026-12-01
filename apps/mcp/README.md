# CAD app (MCP Apps)

The page an agent host renders for CAD: the same `@cad/ui` FileViewer and
renderers `apps/web` composes (`cadRenderers`: every format the viewer opens, a KiCad board and
schematic among them, and the file handler's extensions with them: `cad_server/mcp/server.py`'s
`EXTENSIONS`), behind a different host — an MCP Apps bridge instead of an HTTP origin. The computer's engine serves its tools, page resource and HTTP routes.
`cad mcp` is the stateless stdio shim that agent hosts launch (Codex's plugin line runs it as
`uvx --isolated --no-config --managed-python --python 3.14 cad@<VERSION> mcp`): it starts that
engine once, as `cad server start` does, then forwards JSON-RPC to `/mcp` using its token. Each shim
negotiates a separate MCP session. Closing a shim releases that session and leaves
the engine, its workers and other clients alive.

Which apps are offered CAD's tools, and how, `initialize` decides (`cad_server/mcp/host.py`). **Browser
first**: the CAD server ships to, and offers tools to, one app, the Codex app, the only one whose CAD view
is verified as solid (a tab beside the thread). Only Codex's manifest names a server
(`.codex-plugin/plugin.json` → `codex.mcp.json`); every other app gets the skills alone, and its agent shows
a model in the app's own browser or by the link `cad viewer` prints, as the skills say. A server someone adds
by hand to another app is offered no tools either, whatever that app declares: its `tools/list` is empty,
its connection completes, and its instructions name the `cad` command
([decisions](../../docs/contributing/decisions.md)).

The Codex app, `codex exec` and the `codex` terminal UI all greet the server as `codex-mcp-client`, and from
0.169 the app declares the `io.modelcontextprotocol/ui` extension (`codex exec` may too: unmeasured), so
neither the name nor the declaration tells them apart. The shim reads which program started it from its
parent processes: the Codex app's `codex app-server` shows tabs, while `codex exec` and the terminal UI show
none and are offered no tools, whatever they declare.

| App | What it declares at `initialize` | Offered |
| --- | --- | --- |
| Codex app (`codex-mcp-client`, launched by `codex app-server`) | nothing through 0.163; `io.modelcontextprotocol/ui` from 0.169 (measured 2026-11-15) | tabs |
| `codex exec`, the `codex` terminal UI | nothing, or the extension | no tools |
| Codex where the launcher cannot be read (Windows, a wrapper) | either | tabs; a call whose turn says `exec` is answered as below, by opening the browser, before anything declared |
| Every other app (Cursor, the Claude apps, Gemini CLI, Grok Build, ...) | anything | no tools |

Known limit, not fixed: on Windows the shim cannot read its parent processes, so the `codex` terminal UI there
is taken for the app and offered tabs it cannot show (a turn of `codex exec` is still told by its own metadata).
Its CAD calls answer, but no tab opens; the skills' web link still shows the model.

The shim takes `app-server` anywhere on Codex's command line for the app server (`codex --log-dir DIR
app-server` among them: Codex has options whose values it spells apart that the shim does not list); the Codex
app's own Electron processes (`Codex --type=...`) name no subcommand and are never it.

To add an app back: verify its CAD view in the real app, then add its manifest's server entry and its name
to `host.presentation`, in one change. Only tabs ship: a host that shows views inline in its chat would need the
page to size and retire its cards again, and Cursor (3.25.6, read from its bundle) hands a card no result `_meta`,
so its capability would have to ride elsewhere.

- **Tabs (the Codex app).** **CAD** in the
  sidebar (the home: the models opened before, and Open), a **CAD** tab beside
  each thread, and *Open with CAD* for a model file. The sidebar and every tab are the
  whole viewer under its navbar: the logo first, which goes home (a
  button: a page in an app's frame has no address), then the panel's toggle; Back and Forward; the project's name
  where the file is in one, then the file name; the ⋯, the file menu: Copy path, Copy link (the engine's own page of
  the document, `<engine origin>/<id>?token=<link>`, the origin from the launch's page and the link asked through the
  tunnel; never the tunnel's address), then Open in › Browser and Finder (File Explorer, File manager), a model's Copy
  path and Finder acting on its script (Finder disabled, with its reason, where the script was moved or deleted;
  Browser needs none), then the apps the server finds on this computer for the document's files, through the tunnel as
  Reveal goes (the source's, each export's as "App (file name)", then Default app) — no Export, as this host has no
  downloads; then, at the right, a put-away alert's icon, the view's Display and Preview and, outermost, the update
  button while cad is behind; Back and Forward are dropped on a phone-width view. Then the tool strip, the view's
  panel, the view cube, and Quick Edit. In Preview its own bar (the file's name, its settings, its exit) takes the
  navbar's place. *Open with CAD* shows its file alone, under the same navbar. A tab's name and icon in Codex's tab strip are the page's own `<title>` and icon
  (`shell.html`: **CAD**, and the blue mark as a 32px PNG data URL), which the Codex app (26.1111.21308,
  read from its bundle 2026-11-15) prefers to the tool's title and icon; it takes an icon only as a PNG, JPEG, WebP or GIF
  data URL of at most 8192 characters (or an `https:` URL), so never the tools' `currentColor` SVG. The agent opens a tab once
  (`cad_open`) and drives it (`cad_show`). These remain separate because the host mounts
  the UI from static tool metadata: adding that metadata to `cad_show` would mount a new
  view on updates too. A conditional server result cannot promise host-side tab reuse. Codex starts one `cad mcp` shim per
  thread. Each connects to a separate engine session, so an unnamed view belongs to that thread.

A Codex call made in a turn that shows no app (`x-codex-turn-metadata.turn_trigger: exec`, which the 0.163 app
server's binary sends) never loads this page: its `cad_show` and `cad_open` open the model's page in this
machine's viewer, `/<id>` (the file registered by its id, as a launch registers it), started if none runs
(`cad_server/mcp/browser.py`), in the person's browser through an owner-only redirect file
(`cad_mcp/browser.py`), and answer with the page's URL for the agent to give the person: "opened in your
browser at <url>". The host's stdio process (`cad mcp`) makes that open, in the agent's own environment (its
`BROWSER`, its display), from the page the engine's answer names (`_meta["dev.texttocad/open"]`, stripped
before the host sees it), and tells the engine whether it opened before the host has the answer
(`notifications/dev.texttocad/opened`); the engine, which runs in the environment of whatever started it,
never opens a browser for a tool. Where a browser page already reads that document (the engine's
`Server.in_page`: a version read within the last 90 seconds, or a browser the stdio process said it opened
on it in the last 30), it opens nothing and answers "already open in your browser at <url>"; an open that
failed counts for nothing, so the next `cad_show` opens the page again. Where no browser can be opened from
the stdio process (no display), it answers with the URL alone, as it does a client with no stdio process (a
direct HTTP client): "nothing was opened".
A tab is claimed only on evidence. Strongest first: a view that called back; the call's own metadata (an
exec turn), which comes before anything the host declared; the host the shim found among its parent
processes (exactly as started: `KERN_PROCARGS2` on macOS, `/proc` on Linux, nothing on Windows), and, where
that says nothing, the extension the host declares; and last the name. A Codex client with nothing but its
name gets Codex's catalog, and its `cad_open` says the tab opens with that answer where the app shows CAD
tabs; until a view calls back, its answers that show a model also give the model's web page, "Until a CAD
tab opens in this thread, give the user this link too, to open the model in their browser: <url>". The
Codex app known by its launcher gets the tab alone. A `cad_show` right after a `cad_open` never waits for
that tab: it says the tab is still opening, and the tab shows the model as it first syncs. A host that
renders apps never has a browser opened by a tool.
`CAD_MCP_PRESENTATION=tabs|text` in `cad mcp`'s environment is the development switch: it forces that
presentation on any client, to test the page's tabs outside Codex, or no tools.

**What a connecting app declared** is in the server's log, one line per session at `initialize`
(`cad_server.mcp`, INFO): `client <name> <version>: <tabs views | no tools>, <why> (extensions:
<declared>; launcher: <host>)`, and `a view called back: <app> shows CAD views` at its first call back. The
log is the engine's (`cad server start --foreground` in a terminal shows it; a started engine writes it to its log file).

No tool exports, inspects or draws a picture for the agent: those are the `cad` command's, which the
agent runs in its shell (`cad export model.xbf model.step`, `cad inspect model.xbf`, `cad snapshot
model.xbf out.png`, a model by its `.xbf` and any other file by its path), and every presentation's instructions say so
at initialize, an app offered no tools among them. The three tools
0.11.10 removed (`cad_export`, `cad_snapshot`, `cad_inspect`) are never listed, but a call by one of those
names, from a session that still lists it, answers with the `cad` command that replaced it. No tool builds
source text: to build a shape, wrap the shape in a decorated function and run its script. The web
viewer's Export is a browser download; this page has no Export, having no HTTP origin to download from.

## What each host offers, and why browser first

A record of the hosts' MCP Apps display modes (researched 2026-11-15), the reason the CAD server goes to
Codex alone: a card is small and scrolls away with the chat, and only Codex's tab is a proper view.

| Host | Its modes | Verified with CAD |
| --- | --- | --- |
| Codex app | a tab beside the thread, the sidebar, *Open with CAD*: always full size | yes: its CAD tab draws and its tools answer |
| Cursor (3.29.15, read from its bundle) | `inline` alone: it answers `ui/request-display-mode` with `inline` | its card draws, small, in the chat |
| Claude's chat (claude.ai, Claude Desktop) | `inline`, `fullscreen` (a side panel), the resource's `_meta.ui.preferredDisplayMode` | not verified |
| Claude Code | none: its cards are broken (below) | no |
| VS Code (GitHub Copilot) | `inline` alone | not verified |
| ChatGPT and OpenAI's other hosts | `inline`, `fullscreen` | not verified |
| Goose | `inline`, `fullscreen`, `pip` | not verified |

## Starting: how long a host waits for `cad mcp`

The first start of a release on a computer has uvx fetch it from PyPI, so how long the
host waits for `initialize`, and what it does with a late tool list, decide whether that thread gets
CAD's tools.

| Host | Startup timeout | A late `initialize` | `tools/list_changed` |
| --- | --- | --- | --- |
| Codex (codex-cli 0.169.0-alpha.11.1, measured 2026-11-14) | 30 s where the server config sets no `startup_timeout_sec`; ours (`codex.mcp.json`, and the OpenAI directory's ZIP made from it) sets 300 | a turn never waits for MCP servers; a server answered late (9 s and 25 s tried) has its tools added to the running turn | not acted on for the rest of a turn: a list answered empty stays empty in that turn |

So `cad mcp` answers `initialize` within 20 seconds, inside Codex's 30, whether or not the server has
finished starting; a tool call made before it has is answered with a line saying it is starting. The
repository's `codex.mcp.json` sets `startup_timeout_sec` to 300, so the copies from `latest` and `main`
and the OpenAI ZIP (`scripts/release/plugin_zip.py`) leave uvx time for a first fetch. An older
release's `--startup-timeout N` is taken and ignored.

Which config Codex reads (measured 2026-11-15, Codex CLI 0.153.4 and 0.169.0-alpha.11.1, `codex mcp get
cad --json` in a private `CODEX_HOME`): a folder with the Agent Plugins standard's root `plugin.json` is
read as an Agent Plugin, ahead of `.codex-plugin/plugin.json`, whose interface it still takes, and its MCP
servers come from the root `mcp.json` alone (Codex refuses a Codex-only key there, so no start allowance).
A folder without the root `plugin.json` is read by `.codex-plugin/plugin.json`: `codex.mcp.json`, with
its 300 s. So the repository carries no root `plugin.json` (nor a root `mcp.json`): with the first and not
the second, a copy of `latest` or `main` registered no `cad` server in Codex. Without either, `latest`,
`main`, a development install's copy and the store's ZIP each register `cad` with 300 s (measured
2026-11-15 with both CLIs).

## Claude: no CAD server

Decided 2026-11-13: Claude gets text-to-cad as skills alone, on every install route, the install
command's and by hand: its MCP Apps support was too flaky to build on. A model is shown by the
skills' `cad viewer` link, in the browser pane or the browser.

| Host | CAD's server | Cards |
| --- | --- | --- |
| Claude Desktop (Chat and Code tabs) | none: nothing writes an entry in `claude_desktop_config.json`, and `cad plugin install` (`cad_server/plugin/apps.py`'s `claude_desktop`) takes out the `mcpServers.cad` releases 0.7.6 through 0.11.11 wrote there (the rest of the file kept, a copy of the file as it was beside it) | none |
| Claude Code (its plugin, `claude mcp add`) | none: the plugin carries the skills alone (`cad plugin install` removes no `claude mcp add` server). claude.ai's directory's copy (`claude-plugin`) carries the skills alone too; its copies through 0.11.11 name one, which lists no tools when Claude Code starts it | none |
| Claude Code in a terminal | none | it draws none |

The server offers no tools to a Claude host that starts it (a config someone wrote by hand, or an
older entry until Claude Desktop next starts). What was measured of those hosts, for whoever revisits this:

- **The desktop-config server works in the Code tab.** 2026-10-04: its card drew and `cad_view`
  and `cad_screenshot` answered. 2026-11-09, Claude Desktop 4.23118: the same (the server
  as releases through 0.11.11 wrote it), and again with `developer_settings.json` at
  `"allowDevTools": false`. The first card after the app starts can take a while to connect: a
  `cad_view` about 6 s after `cad_show` said it had not reached CAD's server, and at about 20 s it
  answered.
- **A server Claude Code starts gets cards whose calls the Code tab refuses.** 2026-10-25: "IPC not
  available for MCP tool call" (**No channel**, below); 2026-11-09, in the same session as the working
  card above, the plugin's server (`claude-install`) showing the same file never reached CAD's server.
  anthropics/claude-code#106708 reports the same split. The app carries such calls only with its
  `quietOrchard` gate on, which needs GrowthBook flag 1824765482, off on the accounts we tried. To see
  whether an account has it: `~/Library/Application Support/<profile>/fcache` (`Claude`, or the
  profile's folder) is an 8-byte header, then gzipped JSON whose `features` holds the flags by id.

A server a Claude host starts anyway is offered no tools, as every app's but Codex's. To give Claude Code a
server again, once flag 1824765482 is on and its view is verified: `.claude-plugin/plugin.json` would name a
server config of its own (claude.ai's directory's copy stays the skills alone: `scripts/release/plugin_branch.py`
fails a server in it), and `host.presentation` would name its client. `cad plugin install` takes Claude Desktop's
old `cad` entry out (`cad_server/plugin/apps.py`'s `claude_desktop`); a server there and in the plugin would
list CAD twice in the Code tab.

## The rules

- **One page, told what to show.** Every surface loads this one page. The tool
  that opened it returns a *launch* — `page` (`home` or `viewer`) and `model`, a
  file's absolute path, a model's document id, or none — and the page renders it: the shared
  viewer showing that document, or the home. Agents name a file by its absolute path, a model by its
  `.xbf`'s (a script is never a document), and
  nothing here branches on a surface's name but one: `surface: file` (below).
- **A launch is enough to start.** It carries its `protocol` and the server's `version`; in a tool's result's
  UI-only metadata, beside the capability, it carries the engine's description as it answers this session
  (`_meta["dev.texttocad/server"]`, what `GET /api/server` answers: what the engine does for the page as data, its
  `capabilities`, its platform, its folders, its update and its notices), a document's the document's read
  (`_meta["dev.texttocad/document"]`, what `GET /api/documents/<id>` answers, kept for the view's first open of that
  document: `host/launched.ts`, one read, the next launch's in its place, dropped by an open of another document and
  taken only within a read's timeout), so the page's first request is for its bytes and its step is the document's
  id, and the home's its read of Recents (`_meta["dev.texttocad/home"]`, what `GET /api/home?place=recents` answers,
  every project with it), so the page asks nothing before it draws. A launch that carried no description of the
  engine has the page read it once (`GET /api/server`); one with no read of its document has the view ask the engine
  for the document's id before it names its step (a file the engine has no document for is named by its path, so the
  view says it is not there). They name the person's files, so they are the page's alone: never in the launch
  the model reads; in a show, only the sync carries the document's read. A launch from another build (a tab
  the host restored after another release was installed) says so: the page
  reads only its own protocol's.
- **Every view but a file handler's has a home**: the projects and the library (the documents opened or built
  before, in any view or the web viewer). The navbar's logo goes to it (Recents), from a file and over the home.
  The sidebar (`cad_home`) and a tab with nothing to show open on it; a
  model opened from it is shown in place. The home has the same navbar (the logo, its sidebar's toggle, Back
  and Forward; no file, so no ⋯). It shows one place at a time, from its
  sidebar (Recents, Starred, each project), which is the viewer's panel over the home: pinned it pushes
  the place, in a narrow tab it is collapsed until its toggle (or ⌘\) opens it or a mouse resting there
  peeks it, at a phone's width it is a sheet, and the person's choice and width are kept in the tab's own store. It
  ends in the panel's foot, as a file's panel does: GitHub, Discord and Send feedback as icons, and **Settings**, a
  cog whose menu holds Language, Telemetry, Theme and the version,
  as the
  web viewer's does ([the home](../../packages/ui/docs/viewer-ux.md#the-home)). A page in an app's frame has no
  address of its own, so nothing on it is a link (every card and row is a button); where a launch carried a page, a
  document's ⋯ has **Open in browser**, its page in the web viewer (`navigation.openBeside`, `kind: "browser"`,
  over the same route as the file menu's Open in › Browser, below). The server opens a document's page by its name
  and nothing else, so a project's page is not offered there (`places: false`).
- **A view moves within its project.** A document in a project (a folder a person opened as one: the home's
  Import › Folder, or a folder chosen in Import where it is one button, a Mac's, whose one chooser takes either; a
  standalone document's Import its folder as a project; `cad viewer <folder>`) has the project's
  name before its own in the navbar, which goes to that project's page on the home at the document's folder (the
  document just left ringed there, Escape the way back), and `[` and `]` step through that folder's files; a press
  shows the document in place. A tab and the web viewer do the same, and
  nothing browses the disk outside a project.
- **A view keeps its own history.** As a browser keeps a tab's: every file a
  view showed, and each place of the home the person went to (Recents, Starred, a project's page: the
  view has no address to keep one in; a project's page is one step a folder), in order, the agent's shows and the person's own
  moves alike (`ModelView.tsx`), handed to the viewer as `history`. The navbar's Back
  and Forward, after its logo, over a file and on the home, walk it, each disabled where it
  has nowhere to go. A move after a Back drops what was ahead, and a show of what is already
  on screen adds nothing.
  It is the view's, in memory: another tab has its own, and a view opened
  again starts with one step. A file handler's view, which shows its file alone,
  keeps none.
- **What's new is a tab's.** Once a release with notes is installed, a tab (the sidebar, a
  thread's CAD tab, *Open with CAD*) shows them once, as the viewer does (`@cad/ui/whats-new`),
  kept seen for every view.
- ***Open with CAD* is the file alone.** `cad_file` (`surface: file`) shows the
  file the host handed over, and nothing else, for as long as it is open: no home
  and no project (the host's own file tree is its navigation), no Back or Forward,
  and a renderer's link to another file (a robot's mesh) is plain text. It is drawn
  under the same 40px navbar as every other view, so the panel's toggle is there: first the
  logo, which opens the app menu there, links and all (a view with no home has no foot in its panel), then the
  panel's toggle, the file's name and its ⋯ (no Open in › Browser; File
  info, the file's facts), then at the right the view's Display and Preview, then the update button.
  Preview's bar hides the
  navbar as it does everywhere. Its launch carries no page (`browser`). The agent reads it
  (`cad_view` lists it) but shows nothing in it: `cad_show` refuses its view, and
  the page ignores a show that reaches it anyway.
- **An agent reads the sidebar too, and shows beside its thread.** Each MCP session
  owns its conversation views. Sidebar views alone are shared across sessions in the
  engine’s memory (`cad_server/mcp/sidebar.py`). Selection and capture replies cross sessions
  directly, with no file registry. `cad_show` targets the thread’s tab unless it names
  the sidebar’s view. A session closing removes its sidebar views; stale views expire
  by the same heartbeat rule as other views.
- **One request to the network of its own: analytics with consent.** It goes to `api.texttocad.dev`
  (`apps/api`). The tools and the page say nothing of releases.
  Codex, given two plugins that each name a server `cad`, lists one, the one of the plugin whose id sorts first
  (`text-to-cad@openai-curated` before `text-to-cad@text-to-cad`; `codex mcp list`, codex-cli 0.153.4 and
  0.169.0-alpha.11.1, measured 2026-11-14, no agent turn). The telemetry: the server
  counts its use -- tool calls (not the page's plumbing), view activity from each
  view's sync (`focused`), and the files views show (counted by format, once a day,
  as a view adds one to the library) --
  and sends the counts at most every five minutes (`cad_server/analytics.py`): never a path,
  an argument or a file. A Quick Edit that went is counted through the host's `usage`, and
  crashes are reported too: a tool's call or a route that failed for no reason its caller
  gave, and the page's own (`main.tsx`, sent through the app's one workspace once it is up, `host/crashes.ts`; its frames named by the chunks the inline loader
  made blob URLs of, and by each chunk's debug id), as their type and frames, never a message.
  The build keeps a source map of each chunk as the page runs it (`dist/sourcemaps`, which a
  release uploads to PostHog), leading into the shared packages' own source, whose modules
  load with their maps (`@cad/core/source-maps`): every edit the build makes to a
  module or a chunk is folded into rolldown's map, each import's placeholder is as wide as the
  blob URL that replaces it, and the chunk's debug
  id is the one its edited text and map decide (`@cad/core/chunk-ids`), never the
  id of the unedited chunk the viewer may ship. It is on by default once
  a `cad` command has said so, once, and nothing asks. The app menu's **Telemetry**
  switch (`appSettings`, through `/api/settings`' `telemetry`) changes the answer, one answer for
  this app and the browser viewer. No tool of the agent's reads or changes it:
  the person answers in the menu or with `cad telemetry`. Opt-out deletes the
  installation ID and requests deletion of data sent under it.
- **One page, served as it is built.** Every host is served the file's bytes, and the page offers it
  `fullscreen` alone. `test_codex_contract` pins what Codex is served; supporting another host must not
  change it.
- **Quick Edit offers only what the chat takes.** `chatReach` reads the
  `hostCapabilities` the host answers `ui/initialize` with. **Queue** (the
  context for the person's next message, `ui/update-model-context`) is always offered: Codex forwards the
  method whether or not its frame declares it, so it is not asked. **Send** (the person's message now,
  `ui/message`) needs `message`, and is left out, not disabled, where the host does not declare it. Both
  actions capture the current view and distinct drawn views at the
  press, and the page makes their snapshot packet, with the annotation, which goes inline in the text, whole,
  as from every host. No images or file bytes are attached, even where the host accepts images. In
  Codex, Send from a thread's CAD tab posts into that thread; from the
  sidebar page it goes to the page's own chat tab.
- **Host-neutral shared code.** Host specifics live here and in `cad_server/mcp`,
  never in `packages/core` or `packages/ui`, which choose by capability (the
  prompt destination's `kind`, a port's presence, `environment.compact`). A policy
  test enforces it: `tests/python/global/test_host_neutral_packages.py`.
- **The web client's data path, unchanged.** `createCadClient` gets a `fetch`
  that sends each request as a `cad_http` tool call against the placeholder
  origin `http://cad.invalid`; the server hands it to the engine's one router, the
  browser page's, as the session's own caller (its usage counts, its agent's folder): no session
  keeps a router, caches or export jobs of its own. Everything the page asks of the
  server travels this way, as the web page asks its own, every one under `/api`: its documents (`/api/documents/...`,
  the preview of a model's Parameters drafts among them, `POST /api/documents/<id>/preview`), the home and its
  pictures (`/api/home`, `/api/documents/<id>/thumbnail`), the projects, Reveal, Open in, the person's settings and
  cad's update. One route is the server's own, not the
  viewer's: `/api/local/browser/open`, which opens the web viewer's page of what the view shows
  in the person's browser, for the file menu's Open in › Browser. Only the clipboard stays the host's: a
  view copies through its frame. `cad_sync` and `cad_http` are the page's two tools,
  app-only and absent in text-only hosts. Every
  page launch includes the host connection's capability in result `_meta["dev.texttocad/httpToken"]`,
  which [MCP Apps hosts deliver to the UI](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx#2-tool-results), outside model context; content and structured content never
  carry it. A call refused for it answers
  `structuredContent: {"refused": "capability" | "stale"}` beside the words, and the view says it
  cannot connect (`Unreachable`), with Open in browser. The page sends `x-cad-app` with HTTP calls, and the same capability
  as the `app` argument of `cad_sync`; both refuse a call
  without it: a host is asked to keep app-only tools from the model, and the server
  does not rely on it. The server validates
  it before routing or serving cached ranges. An arbitrary guard header, view
  id, or caller assertion cannot grant app access; another host connection's
  capability fails. The local host itself retains installation-level authority.
  The fetch is a distinct function, so workers are handed bytes rather than URLs.
- **No reply a host cannot read.** A reply is one JSON-RPC message, its body
  base64 (4/3 of its size), and a host that caps one message closes the
  connection past the cap, disconnecting its shim and views: the MCP
  TypeScript SDK's stdio reader caps it at 10 MiB unless a host sets more
  (Claude Code 16 MiB, Claude Desktop 32 MiB). So no `cad_http` reply carries
  more than 4 MiB of body (`TUNNEL_REPLY_MAX_BYTES`), a message under 5.6 MB,
  for any model: every GET asks for its first 4 MiB as a byte range,
  and a longer body comes back a range at a time, which the tunnel puts together
  for the client. A part of a body that changed meanwhile (its `etag`) fails the
  read. The server refuses any reply still longer (502), and an agent's
  screenshot longer than that, rather than send it. 4 MiB loads as fast as 8 MiB
  did. A file is read a part at a time from the file; a body a route makes in memory (a preview's `.xbf`,
  an engine read a route relays) is produced once: each later part names it
  (`if-range: <etag>`) and is cut from the body the first part kept, never by
  running the route again.
- **The view core comes through the call too.** A model, an `.xbf`, a STEP and a drawing (a DXF) are read in the
  page by the view core, a WebAssembly module in Workers (`@cad/core`'s `lib/xbf/viewCore.js`): its manifest and module are the
  engine's (`GET /cad-occt/manifest.json`, then the module it names, `/cad-occt/cad-occt.<digest>.wasm`, and the
  notice and licence texts beside it, which the engine serves from the cad-occt package, as the viewer's page has
  them), read through `cad_http` a range at a time as any long body (the module is 13.6 MB, four parts), compiled in the page and handed to the Workers, which the build inlines as blob modules as it does every
  other. The document's file comes the same way (`GET /api/documents/<id>/file?name=`), and is kept in the
  frame's IndexedDB by its document, name and version, so it is sent once a version. The kernel needs two things of the host's frame
  policy: `script-src` with `'wasm-unsafe-eval'` (or `'unsafe-eval'`, which includes it), to compile the module, and
  `worker-src blob:` (or, with no `worker-src`, `script-src blob:`), to start its Workers. The MCP Apps
  specification's default policy (`default-src 'none'; script-src 'self' 'unsafe-inline'; …`) has neither, and a host
  that keeps it refuses the kernel: the page asks once, cheaply (an 8-byte module, a one-line Worker), before any of
  the module is fetched, and a model's view then shows its picture, says in one sentence that this app's frame does
  not allow the 3D kernel to run, and offers Open in browser, where the engine's page has no such restriction.
  A drawing says the same of the CAD reader (the view core, which reads it), with the same Open in browser, and
  nothing of it is fetched either. Boards, schematics and mesh files need neither and draw as before. A Worker refused with WebAssembly
  allowed counts as refused: the kernel on the page's own thread would hold a large model's view still for
  seconds. The resource does not declare the proposed `_meta.ui.csp.wasmUnsafeEval`: no host is known to read
  it yet, and what Codex is served is pinned (`test_codex_contract`).
- **A shell the host keeps; the app the engine runs.** The resource a host fetches,
  and may keep as long as it likes, is a small shell (`dist/shell.html`: `src/shell.ts`,
  `host/shell.ts`, built by `vite.shell.config.mjs`), named by the engine's release and
  its build (`ui://cad/<release>/<build>/app.html`). It loads the app from the engine that
  answers it (`GET /app`, `dist/app.js`), through `cad_http`; where the host refuses
  that call, or the server refuses the view's capability, it shows the app's own notice that this chat
  cannot connect (**A view says why it cannot work**, below), in words taken from `@cad/ui`'s
  dictionaries as it is built (`scripts/shell-words.mjs`), so it carries no dictionary of its own.
  So a view a host kept runs the engine's release, and a new release needs no
  new resource. The app is one module, with its styles, scripts and workers (as blobs)
  inside it, and the build fails if anything would be left outside the two: the host
  serves one resource and nothing beside it. Its scripts are still split where
  the app imports lazily (each renderer): each chunk is a gzip'd string
  that becomes a blob module only when something imports it, so a view parses
  what it shows rather than all of the app (`vite.config.mjs`). `dist/index.html` is the
  same app as one page, the build's entry, kept for the release's source maps; opened outside the shell it only
  says that it runs inside an agent app (`main.tsx`).
- **Both pages ask browsers not to translate the app** (`translate="no"`, `class="notranslate"` on `<html>`, and
  `<meta name="google" content="notranslate">`, in `shell.html` and `index.html`): it speaks its own locales,
  and a browser's page translation rewrites text nodes React owns, so React's next commit throws `NotFoundError`.
- **Nothing waits unseen.** While the home's list is read, placeholder cards (or
  rows) stand where the models will be; a model being opened shows a spinner over
  its picture, and takes no second press, until the launch switches to the
  viewer, whose own progress takes over.
- **A view says why it cannot work, in words a person can act on.** Three states, never
  confused, and never a host's or a transport's own error string (`host/channel.ts`,
  `Connection.tsx`, `tunnel.ts`'s `tunnelFailure`), and names the browser, never the viewer
  ([Naming the page](../../packages/ui/docs/viewer-ux.md#naming-the-page)):
  - **No channel.** A host can draw the page and carry none of its calls back (the Claude app's **Code tab**,
    observed 2026-10-25, answered every `tools/call` of a card with its own error, "IPC not available for MCP tool
    call"). A call the host itself refuses (a JSON-RPC error: not a timeout, not the engine's answer) before any
    call came back means none: the view then shows one notice and nothing else, no home and no library: "This chat
    can't connect to CAD's engine. Open the model in your browser instead." (the home's says "Open CAD in your
    browser instead."), and **Open in browser**, the launch's `browser` page, through `ui/open-link` where the host
    declares `openLinks`, else as a plain link to a new window. With no page in the launch it says "Ask your agent
    to open the model in your browser instead." and links nothing. Where the shell's own call for the app is
    refused, the shell says the same notice in its place (`host/shell.ts`'s `unconnected`, the line and its words
    `host/unreachable.js`'s).
  - **The plugin stopped.** Calls came back, then four syncs in a row failed: the banner over
    the view says what to do in that host, naming it as it named itself at `ui/initialize`
    (`hostInfo.name`, mapped in `host/hostName.ts`: Codex, Claude, Cursor, Gemini...; "this app" for
    one it cannot name): "The CAD plugin stopped responding in this
    thread. Quit and reopen Codex to restart it."
  - **The engine refused or failed.** Its own one-line reason, where the viewer shows a
    request's failure. A call that got no reply fails in words of ours ("This chat cannot
    connect to CAD's engine.", "The CAD plugin did not answer in time.", "The
    CAD plugin could not be reached.").
- **A launch carries its page.** Every launch a tool hands a tab carries, where the engine gives a page,
  `browser` (the viewer's page of what it shows, the same link — a page URL's `?token=`, good until the token is
  rotated ([the web README](../web/README.md#launching)) — a Codex whose launcher is unknown gives the agent with
  each show until a view calls back, loopback only), so the view needs no call to read it
  (`cad_server/mcp/server.py`, `_reach`), for Open in browser and the notice above; the shows its sync carries
  carry it too, and the file handler's carry none.
- **Nothing is held open, and a view makes one call a second.** A host relays
  every call its views make through a few slots they all share, and holds a call
  until one frees: a call held open by one view queues every model load, picture
  and pick of the others behind it, and the MCP Apps standard has no way for a server to tell an open view
  anything: an app-only tool the view polls is its own pattern. So a view syncs (`cad_sync`, `host/sync.ts`),
  answered at once, about once a second (`views.POLL_SECONDS`). Up go what it
  shows — its model, its state whenever that changed (what `cad_view` reads),
  that a person just touched it — its answer to a capture, and what it watches: the documents (by id),
  places of the home and export jobs (by id) its subscribers name (`sync.subscribe`), with the cursor the last
  answer gave, which a subscriber coming or going lets go of, so whoever watches anew hears what each is now.
  Back come the agent's requests for it (`requests`: `show`, `capture`) and the engine's events since that
  cursor (`events`, the ones the browser page's event stream carries, the current state of each where the
  cursor was for something else; `cursor`), which the sync hands to each subscriber that watches what an event
  is of, each change once; an export job's only to who names it, as one engine's jobs are every view's. A name
  the engine refuses (`watchError`) is told once to the subscribers that named it (a `refused` event) and no
  longer sent; the rest go on. A capture's answer whose sync failed is sent again once, then as words saying it
  could not be sent, then let go: a host that refuses a long message never stops the sync. What it watches stays watched while it syncs, so a model's worker stays warm. The
  document on screen is one: its next versions come back on the sync, which the view reads; so is the home's place
  on screen (its `revision`), which the home reads again only when it moves, and the engine's facts and the
  settings. A sync that brought the agent's requests, or with an answer to send, is followed by the next at once.
  A document the engine is still reading answers `202` until it holds it, holding a call a quarter of a second at
  most: nothing holds a call open, and nothing but the sync is asked on a timer.

- **A capture is of the model asked about, once it is drawn.** An agent captures
  right after it opened a view, showed a model or rebuilt one, so `cad_screenshot`
  waits rather than refusing: for a tab it just opened (`cad_open`) to sync for the first time
  (`OPENING_SECONDS`), then for
  the view to show that model loaded and drawn (`host/capture.ts`,
  `CAPTURE_SETTLE_MS`), within `views.CAPTURE_SECONDS` in all. A capture asked with
  a show is of the model shown, never of the one the view is leaving. The PNG, shrunk to fit one message
  (`fitCapture`), rides whole on the view's next sync (`capture`), at once. What it
  cannot wait out it says: a model that did not finish
  loading, a view out of sight that did not answer.

## The update button

The view shows the update button the browser viewer shows (`@cad/ui/update`, [the web README](../web/README.md)),
outermost in its navbar, while a global install of cad is behind a newer release of its own major: its launch carries
what the engine last knew (`update` in its description, `auto_update.button`, null where cad cannot update itself), so
it draws with the view, then as the engine says it changed (its `engine` events, on the sync). A click (the download
icon, "Update") is, at once,
`POST /api/local/update` through
`cad_http`, the same request as `cad update`. While the update runs the view
asks where it is; the server restarts onto the new release, and the four failed syncs that would say the plugin stopped say
nothing then (the shim opens a new session with the server that comes back). Once a server of another release
answers, the view loads that release's app in its own place (`host/release.ts`, the shell's `reload`), which says it
is updated, once, and suggests restarting the host app, which reads a release's skills only as a session starts; a
view whose shell is from before `reload` says CAD was updated instead. A failed update is the viewer's alert card,
as in the browser (`CadViewer`'s `alert`), from the server's record; its X puts it away on the server, through
`cad_http`, behind its icon in the navbar.
The project's notices for this cad (`notices` in the same description) are said in that view too, one at a time,
after a failure on screen, as in the browser: their words as text, Learn more to their link (opened through the
host), and Dismiss, which the person's settings keep (`/api/settings`' `notices`, through `cad_http`), so a notice
dismissed in a view is dismissed in every view of both apps.

## Protocol migration

Protocol 11 replaces protocol 10: a launch names no `recents`, `projects`, `pick`, `pickAny`, `reveal`, `cadUpdate` or
`platform`; the engine's description rides in the result's `_meta["dev.texttocad/server"]` (what the page does is its
`capabilities`, as data) and the home's first read in `_meta["dev.texttocad/home"]`; every request the page sends
through `cad_http` is under `/api`, `POST /api/local/browser/open` the server's own among them. A page of an earlier
build says CAD was updated.
Protocol 10 replaced protocol 9: a launch that shows a document carries its read (`document`, from the result's
`_meta["dev.texttocad/document"]`); `cad_sync` takes what the view watches as `watch: {documents, places, exports}`
with the `cursor` its last answer gave, and its answer to a capture as `capture`, and answers the agent's requests as
`requests`, the engine's events as `events` with the next `cursor`, and each refused name in `watchError`;
`cad_capture_reply` is removed, and `watch.file` and the catalog revision with it. A page of an
earlier build says CAD was updated.
`cad_http` is app-only, as the page's other tools are: agents no longer read or turn
off telemetry through it (the person does, in the menu or with `cad telemetry`). The
page is unchanged, so the protocol is too.
Protocol 9 replaces protocol 8: `cad_sync` and `cad_capture_reply` take the session's
app capability as an argument, as `cad_http` takes it as a header, and refuse a call
without it or with another session's; a page from an earlier build says CAD was updated.
Protocol 8 replaced protocol 7: reopen restored views so their launch carries the
app capability. `cad_telemetry` is removed, with no alias.
The obsolete features route and shared client's `features()` are removed.
Quick Edit has no enable/disable setting in either app; stale `features.quickEdit`
values have no reader and cannot hide it. Settings files need no conversion.

## Host adapter (`src/host`)

| Module | What it is |
| --- | --- |
| `bridge.ts` | JSON-RPC 2.0 over `postMessage`: requests, the opening tool's result, host context, teardown; a failed request's `kind` (the host refused it, it timed out, the page closed) |
| `channel.ts` | whether the host carries the page's calls to its server: what it declared (`serverTools`, `openLinks`), then what its calls showed (`Connection.tsx` shows the view or the notice by it) |
| `server.ts` | typed calls to the page's two tools, its sync and `cad_http`; the launch, a document's read and the sync's shapes |
| `capture.ts` | a capture once the view shows the model asked about, loaded and drawn (`captureSettled`, within `CAPTURE_SETTLE_MS`), and the PNG shrunk to fit one reply (`fitCapture`) |
| `parts.ts` | a `cad_http` reply's body read whole, the one reader the tunnel and the shell share: a long body a range at a time, each later part naming the first's `etag` (`if-range`) and checked to be the next `206` part of that body, and a gzip'd one inflated; it imports nothing, so the shell's bundle stays small |
| `tunnel.ts` | the `fetch` over `cad_http`, a long body read whole by `parts.ts`, and the CAD client over it (`App.tsx` makes one per view): the library, Open, Reveal and the person's settings among its requests |
| `prompt.ts` | Quick Edit's chat: `chatReach`, what the host's chat takes, and the prompt port over it — Queue through `ui/update-model-context` (a text block titled `Quick edit · <file>`, its snapshot packet inline, kept until the host clears its model context), Send through `ui/message` — with references as absolute paths (Copy Prompt spells them as copied references are) |
| `live.ts`, `sync.ts` | the mounted view's live controller (`@cad/ui/host`'s registry), and its sync (`cad_sync`), every second: its state for the agent and its answers to captures, the agent's requests (`show`, `capture`), and the engine's events of what its subscribers watch (`subscribe({documents, places, exports}, onEvent)`, each change once, and `refused` for a name the engine refused) |
| `launched.ts` | the document read the view's latest launch carried, ONE, kept for the view's first open of its document (`take`) within a read's timeout, dropped by an open of another |
| `crashes.ts` | the page's crashes, kept until the app's workspace takes them (`sendCrashesTo`), the page's one way to the engine |
| `theme.ts` | the document's appearance following the host's theme until the app is up (`followHostTheme`), then the app's alone: the person's Light or Dark holds through any change of the host's context |
| `files.ts` | a document's files kept in the frame by version (`createDocumentFiles`: `read(id, name, version, {signal})`): kept bytes, else `GET /api/documents/<id>/file?name=` through `cad_http`, a part at a time, each part checked to be that version (its `etag`), and kept; in the store the view core's module is kept in (IndexedDB, one bound, the entries used longest ago going first), and nothing kept where the frame has none |
| `shell.ts` | the shell a host keeps (`src/shell.ts` starts it): the engine's app read through `cad_http` (`APP_ROUTE`, `/app`), a long one a part at a time (`parts.ts`), and imported; what it hands the app (`__cadShell`: the bridge, the launch and the opening result, and `reload`, the engine's app loaded again in place after an update); where the call is refused, the no-channel notice (`unconnected`) |
| `release.ts` | an update's end in the view: the next release's app loaded in place of this one (`loadNextRelease`, through the shell's `reload`), and the note the app loaded reads to say it is updated (`followedUpdate`) |
| `capability.ts` | the page's capability: the launch's result `_meta` |
| `unreachable.js` | the can't-connect notice's words, which the app's notice (`Notice.tsx`) and the shell both say in one look (`src/notice.css`): the line by whether there is a page and a model, or a capability from before CAD restarted (`refusalOf`), the button, and the launch's page |
| `clipboard.ts` | the frame's clipboard, every copy's: the asynchronous clipboard where the host grants it (the resource asks for `clipboardWrite`), else the page's own copy command, still inside the press, for text |

`ModelView.tsx` is the page: the shared `CadViewer` (`@cad/ui/cad-viewer`,
the one the web Viewer shows) showing the launch's model, with this host's ports — its
tunnel, the documents and the engine's workspace over it (`host/tunnel.ts`: `createTunnelClient`,
`createTunnelWorkspace`, whose pictures are their bytes: a frame cannot load the tunnel's addresses), what every page
with an engine does alike (the shared shell, `@cad/ui/shell`: the person's settings, cad's update, the file menu,
usage, the folders a Quick Edit names this computer's files from), its chat, the app menu's links (its Send feedback
and an alert's Report Issue open a new issue), followed through `ui/open-link`, and its history, in memory
(`createMemoryHistory`: every document and each place of the home the view went to, the agent's shows among them, a
show of what is on screen adding none). A view keeps its tab record in memory (`App.tsx`): the model on screen keeps
its view — camera, Display settings, pose — through updates of it, and leaving it for
another model or the home sets that view aside, in memory, until the model is shown again in the same view, as in
the web Viewer. A view the
host creates again (its frame re-created) starts afresh: nothing names a view across its
frames, so there is nothing to keep its record under. `App.tsx` frames it, the full page, under the navbar in
every view, the file handler's too (above). The file menu's
**Open in › Browser** (the host's `fileActions.perform.browser`, `ModelView.tsx`, which `App.tsx`'s
`openBrowserPage` implements) opens the web viewer's page of the document on screen: the page each launch carries (`browser`: the document's, `/<id>`
with the link, or the home's), and for a file the person opened that no launch named, the
web viewer's home with the same link, where that file leads the library. The server opens it
itself, on this computer: a choice posts the document the view shows (its path or id, never a
URL) to `POST /api/local/browser/open`, a `cad_http` route of the app's alone, and the server opens
the browser on an owner-only redirect file, so the token is on no command line (a host need
not follow a link to a loopback page, and Codex does not). Only where the server can open no
browser (503: no display, a remote shell) does the
view open the launch's page through `ui/open-link` where the host offers it, else as a plain
link. A view whose launches carried no page (the engine gave none) has no Browser item; the home,
which has no file, has no file menu. In a tab, Codex's composer floats over the page, and the
home's list scrolls clear of it (`--cad-host-bottom-inset`). The view's corner (the cube, or a
flat view's zoom) stands at the top in every host,
the bottom row Quick Edit's; here, across sidebar, thread and file views, it
sits at the top-left, mirrored, clear of the sidebar chat button's side: `App.tsx` supplies
`--cad-viewport-corner-left: 2px` and `--cad-viewport-corner-right: auto`.

## Engine transport

The engine exposes authenticated Streamable HTTP at `/mcp`. Its door (`cad.engine.door`: a
named pipe on POSIX, a localhost port and token file on Windows) supplies the endpoint and
token; the shim sends Bearer authentication.
Initialize creates an opaque `Mcp-Session-Id`, which accompanies subsequent POSTs
and DELETE. Requests negotiate a supported MCP protocol revision. JSON replies need
no SSE stream, so GET returns 405. Missing sessions return 400; expired sessions 404.
When the engine restarts or a session's idle hour passes, the shim opens a new session
with the host's own initialize and sends again only the request the engine refused
unseen (404, a 403 from an engine whose token is not this shim's, or a refused connection);
the host never reconnects. Views start over with the new session, and
mutations are never replayed. The app capability does not: the shim makes one for its host
and gives it to every session it opens, so the views the host shows sync again with the new
session at their next call. Only a view from before the host restarted the shim carries one
no session takes.
Host-specific capability corrections live in the stdio transport (`cad_mcp/shim.py`). A kernel document's and a
drawing's changes come with the view's sync; a KiCad document's and a robot's version polls use `wait=0` in the page’s
tunnel so they never occupy a host call slot. The engine has no such
host-specific timing rule. Codex's manifest launches `cad mcp`.

## Develop

```bash
npm run build:mcp                             # packages, then this app
npm --prefix apps/mcp run typecheck          # tsc over src/ (the Vite build checks no types)
npm --prefix apps/mcp run test               # jsdom units
scripts/install/dev_install.py codex          # run it in the Codex app
```

`scripts/test/test-js.sh --select mcp` is what CI runs: the type check, the tests,
then the build. A build names itself in the app menu (`vite.config.mjs`, through
`@cad/ui/build-id`): the release's own build shows `v<VERSION>`, any other
`v<VERSION>-dev.<commit>`, the commit of the checkout it was built from. `scripts/install/dev_install.py --help` lists every host it takes (CONTRIBUTING.md, "Test In Agent Apps"). A checkout's `cad mcp` serves `apps/mcp/dist` when it exists
(`CAD_MCP_APP_DIR` overrides it); a wheel serves `cad_server/_runtime/mcp`,
built by `scripts/bundle/bundle.sh`.

## Live models

A model is shown by its document's id, as the web Viewer shows it: the view reads the document
the engine holds and never builds or imports a script, and no project lists one. It is in the
library by the engine's record, which its run wrote, with its picture, and in the project its script is in, where
there is one. Rebuilding the model updates the
same view: its renderer follows the document's version, and the sync's events say its files changed.

The stdio peer exits with its host session; it deletes only that MCP session.
There is no viewer subprocess or file-backed sidebar registry to clean up.
Restart the installation engine explicitly after editing its Python source.
