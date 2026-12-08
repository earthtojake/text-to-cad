# cad mcp

What an agent app starts for cad's CAD app (`cad mcp`; `cad-mcp`, its command in releases before, is the same entry
point): it serves the app MCP on its standard input and output, in its own process. Imported as `cad._mcp.stdio`, part of the
`cad` distribution.

Every message is answered by the protocol core (`cad._mcp.core`), the same one the viewer's `/mcp` route
answers earlier releases' stdio relays with, over a router of this process's own (`transport.App`). The CAD app's page
reads through it, by its card's call (`cad_http`), the documents' bytes, the view core's files beside the page, and
the models live workers hold, from the record they keep. Two of these processes at once (an app starts one per
conversation) share what must be shared through files: the record, the library.

**Its views' capability.** Every launch hands its page, in the result's UI-only metadata, the capability the page's
own tools take (`cad._mcp.capability`). It is the user's, not this process's: the first `cad mcp` makes a random key
and writes it, whole and once (`Folder.create`, `0600`), to `mcp/capability` in cad's state folder, a file only that
user can read, never in a project's folder, and never printed or logged; every later `cad mcp` of that user reads it.
So a view a chat app draws again from a result it kept, after the `cad mcp` that launched it ended (Claude keeps a
thread's page until it restarts; Codex starts one `cad mcp` per thread), connects to the one that answers now. A
key an earlier release's relay names for its session is not taken: the session hands out the user's. Where the file
cannot be made or read -- the folder cannot be written, or the file is readable by anyone else -- this process makes
a key of its own, which ends with it, and logs why, without the key. A view whose key is refused (`stale`: an earlier
release's, whose key was its process's own, or one from before the file was removed) or whose launch speaks an
earlier protocol asks for its launch again (`cad_resume`, app-only, `{page, model, surface}`), and starts on the
answer, the same page and document; the shell loads the app first, for `GET /app` is answered whatever key the call
carries (the app's code is the file every install of the release ships).

The key keeps the page's tools from a model, where a host fails to keep app-only tools from it: the model never sees
the key, which rides only in metadata the host hands the page. It is no boundary against the user's own programs:
any process of theirs can read the file, as it can read their documents and the viewer service's own token, and could
then call the page's tools through a host connection it already has. Kept now beyond one process, a key that leaked
(a host that logged a result's metadata, a copied chat) keeps working for later `cad mcp` processes and every host
connection of that user, until the file is removed; removing it ends every key handed out, and views then ask for
their launch again. `cad_resume` hands the key where `cad_open` does, to the result's UI-only metadata, so a model
that can call it learns nothing it could not by opening a file.

**Its tools.** The Codex app is offered its surfaces' tools, the app's entry points (`cad_home`, `cad_tab`,
`cad_file`), `cad_open` and `cad_show`, which show a model in a tab, the page's own tools (`cad_resume`, `cad_sync`,
`cad_http`),
and the verb tools, `cad_build`, `cad_inspect`, `cad_snapshot`, `cad_export`, `cad_dfm`, `cad_list`, `cad_delete`,
`cad_push` and `cad_clone`; every other app is offered none
(`cad._mcp.host`). A verb tool is its `cad` command: one catalogue (`cad._mcp.catalog`) reads each tool off its
command's parser -- its title the command, its description the verb's summary and forms, an argument per positional
and option with the parser's own help: the file is `source` (`cad_build`'s, the script and its model,
`/abs/arm.py::arm`), the file `cad export` and `cad snapshot` write `dst`,
`--min-volume` is `min_volume`, a repeated option an array, a switch a boolean. A call runs the command with `--json`,
in a process of its own, from the agent's folder (where any other path an option names is read from), its words handed
on its standard input, never on its command line, which holds less than a call may give (a Quick Edit packet's ink
passes Windows' 32,767 characters), and answers what it printed: its JSON as the result's structured content and as
its text, and a refusal of the command's own (`{"ok": false, "error", "reason"}`) as an error result with that JSON; a
process that cannot be started is an error result that says why. Its standard input stays open while it runs, its
leash: a call the app cancels (`notifications/cancelled`), and every call still running as this process leaves, is
stopped, its command ended at once and the call answered that it was; and should this process go without leaving
(killed), the leash's end ends the command. On macOS and Linux the command runs in a session of its own, which ends
with it, every process it started in it too; on Windows each process the command keeps on its standard input (a
check's process, a STEP's parsing process) ends as that input does. What a command starts for everyone, the viewer, a document's
reader, a script's worker, is never the call's, and is left as a command run in a shell leaves it. A command that
waits for work on the remote (a build there, a verb on a document's link) is let go first: its standard input is
closed, and its leash cancels the task it waits for (`cad._share.tasks.abandon`: `DELETE /api/tasks/<id>`, 5 s at
most) before it ends; one that has not ended 8 s later is ended as any other. So a call stopped leaves no build
running on the remote to commit a document nobody reads. A cancellation of a
call that is not running is nothing, and is not kept. `cad_snapshot` answers beside its JSON each picture the
command wrote, read from the file its answer names (`output`, or each of `pictures`'), as MCP image content (base64,
`image/png`), so an agent that cannot open a file of this computer still sees it: at most 8 pictures, each at most 3
MiB of PNG (its base64 under the 5 MB an image most hosts take, `catalog.IMAGES`); one past either, gone or no PNG is
named by its path in a text item after the images, and is still its file. `source` and `dst` are absolute paths, as every tool
names a model; a model's id or a link is the command's to read. A path is on this computer and a document's link is
on the remote (the CLI's **Work on the remote**), and the tools follow the commands: `cad_inspect`, `cad_snapshot`,
`cad_export` and `cad_dfm` given a document's link as `source` run on the remote, as the signed-in account, with the
same arguments and the same answer, `dst` still an absolute path of this computer's, where the file is downloaded;
`cad_open` and `cad_show` show a file of this computer's and refuse such a link, saying which tools take it. A call
waits for its task as the command does, and a call the client stops cancels the task (above). `cad_build` is `cad
build`: one model of a script of this computer's built in the environment `cad run` makes for it, its report (or the
addresses of a script's models, where it declares several and the call names none) answered as its JSON; with
`remote` true it is `cad build --remote` (`name`, its `--name`; `out`, its `--out`, the document the build keeps
where that is not the script's own): the script's text built on the remote, the report answered with the document
the build committed (`document`: its id, name, version and link) and its `task`. `cad_list` is `cad list`: the
home's read of a place of this computer (`place`, Recents where none is named; `search`, its `-q`), answered as the
read's own JSON, what the viewer's `GET /api/home` answers; it reads, and starts no viewer; with `remote` true it
is `cad list --remote`, the signed-in account's documents on the remote by the same read, each row's `path` its
link. `cad_delete` is `cad delete`: what this computer keeps of the file or the project `source` names forgotten,
and nothing deleted; or, where `source` is a document's link, the account's document deleted on the remote, which
cannot be undone: without `yes` the call changes nothing and is refused (`confirmation_required`), the agent's cue
to ask the person, and `yes` true says they agreed. So it is annotated by the most it does, no read (`readOnlyHint`
false) and destructive (`destructiveHint` true), and its description says each thing it forgets and what a link
deletes. `cad_push` is `cad push` of one file (`source`, with `name`, `share`, `no_source` and `yes`): the file
uploaded to the signed-in account as its document's next version, or a new document, its answer the command's JSON
(the document's id, version and link, whether it is shared, what went); it replaces what the account's document
held and may make it readable by anyone (`destructiveHint` true), and the first share on a computer is refused with
what would go (`confirmation_required`) until `yes` says the person agreed (**Sharing**). `cad_clone` is `cad clone`:
a document's `link` and the folder its files are written into, `dst`, which the tool requires, since a call has no
folder of its own for the command's default; it writes a folder that is not there yet and runs nothing. Each of the
nine reaches the remote where its call asks it to, and says so (`openWorldHint` true). There is no sign-in tool, and `cad mcp` never signs in: a tool
that needs the account and has none answers the command's `signin_required`, naming `cad login`, which a person
runs. The remote's MCP server lists its tools from the same catalogue, where each argument says
which server offers it (`dst` and the options that name a path of the computer's locally alone, an export's `format`
hosted alone), and each tool which server offers it: `cad_build`, `cad_list`, `cad_delete`, `cad_push` and
`cad_clone` locally alone (`catalog.LOCAL_ONLY`), for the remote's tools of the first three names are its own, no
command's -- its `cad_build` builds code sent to it, its `cad_list` lists the account's files and its `cad_delete`
deletes one of them (hosted.md) --, and a push and a clone move a document between a computer and the account, which
only the computer's side does; each is left out of what the remote takes (`catalog.listed("hosted")`: its package carries the catalogue's
module itself, no copy), and `tests/python/packages/cad/mcp/test_catalog.py` holds the catalogue to the parsers. Each tool's exchanges are data, `tests/mcp/verbs/<tool>.json` (a call,
then the structured content it answers, what changes from run to run masked, and the images beside it), which `cad mcp` answers over stdio and
its command prints alike.

What it does on its own:

- **Starts the viewer and the base as it begins**, on a thread it never waits for, so the first answer is never
  late for them. The viewer is started where none runs, detached, and silent where it cannot start. Where cad is
  installed globally and this process is another cad (Codex's plugin line runs `cad mcp` from uvx's cache, at the
  plugin's release), it is the installed cad's, by its own `cad server start`, so the viewer is the one that updates
  itself. Where no cad is installed and this process runs from uv's cache, it first installs cad, once, with
  `uv tool install --managed-python --python 3.14 cad` (the Python flags are cad's own and may change with any
  release), within four minutes, never with `--force`: where uv refuses, the viewer is started by this process's
  Python and the log says why. Run from anywhere else, it starts the viewer, detached and never waited for, where none runs. The base, the
  environment the CAD kernel runs in, is made where it is not.
- **Serves the CAD app at its own release**, the plugin's, whatever release the viewer runs. The app is never offered
  an update: its page has no update button and its agent no update line.
- **Asks the viewer for what only it has**: a web viewer page's link (`cad_show` in an app that shows no views), a
  card's Copy link, and whether a browser page shows a model (its `page` op; a viewer of an earlier release, which
  has none, cannot say, so this process opens the browser on each model once). Where no viewer answers, a launch waits
  for the one it started only while that start may still be under way, then answers in one line.
- **Opens the person's browser** where a `cad_show` in an app that shows no views asks, in the app's own environment,
  and tells its session whether it opened.
- **Says which app started it**, read from its parent processes: this process offers its tools to the Codex app
  alone, told from `codex exec` and the Codex terminal UI by that program, whatever the app declares.
  `CAD_MCP_PRESENTATION=tabs|text` in this process's environment is a development switch: that presentation is
  then served to any app, for testing. `--startup-timeout SECONDS`, which configs of releases before give, is taken
  and ignored.

Ending: it leaves when its input closes, or on SIGTERM, SIGHUP or SIGINT, the verb tools' commands still running
stopped and its app closed, whatever signals follow.
