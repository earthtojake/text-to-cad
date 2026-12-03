# cad mcp

What an agent app starts for cad's CAD app (`cad mcp`; `cad-mcp`, its command in releases before, is the same entry
point): it serves the app MCP on its standard input and output, in its own process. Imported as `cad._mcp.stdio`, part of the
`cad` distribution.

Every message is answered by the protocol core (`cad._mcp.core`), the same one the viewer's `/mcp` route
answers earlier releases' stdio relays with, over a router of this process's own (`transport.App`). The CAD app's page
reads through it, by its card's call (`cad_http`), the documents' bytes, the view core's files beside the page, and
the models live workers hold, from the record they keep. Two of these processes at once (an app starts one per
conversation) share what must be shared through files: the sidebar's views (`sidebar.json`, under a lock), the
record, the library.

What it does on its own:

- **Starts the viewer and the base as it begins**, on a thread it never waits for, so the first answer is never
  late for them. The viewer is started where none runs, detached, and silent where it cannot start. Where cad is
  installed globally and this process is another cad (Codex's plugin line runs `cad mcp` from uvx's cache, at the
  plugin's release), it is the installed cad's, by its own `cad server start`, so the viewer is the one that updates
  itself. Where no cad is installed and this process runs from uv's cache, it first installs cad, once, with
  `uv tool install --managed-python --python 3.14 cad` (the Python flags are cad's own and may change with any
  release), within four minutes, never with `--force`: where uv refuses, the viewer is started by this process's
  Python and the log says why. Run from anywhere else, it starts the viewer, detached and never waited for, where none runs. The base, the
  environment a STEP is read in, is made where it is not.
- **Serves the CAD app at its own release**, the plugin's, whatever release the viewer runs. The app is never offered
  an update: its page has no update button and its agent no update line.
- **Asks the viewer for what only it has**: a web viewer page's link (`cad_show` in an app that shows no views), a
  card's Copy link, and whether a browser page shows a model (its `page` op; a viewer of an earlier release, which
  has none, cannot say, so this process opens the browser on each model once). Where no viewer answers, a launch waits
  for the one it started only while that start may still be under way, then answers in one line.
- **Opens the person's browser** where a `cad_show` in an app that shows no views asks, in the app's own environment,
  and tells its session whether it opened.
- **Says which app started it**, read from its parent processes: the server offers its tools to the Codex app
  alone, told from `codex exec` and the Codex terminal UI by that program, whatever the app declares.
  `CAD_MCP_PRESENTATION=tabs|text` in this process's environment is a development switch: that presentation is
  then served to any app, for testing. `--startup-timeout SECONDS`, which configs of releases before give, is taken
  and ignored.

Ending: it leaves when its input closes, or on SIGTERM, SIGHUP or SIGINT, its sessions' sidebar views forgotten.
