# Security Policy

## Scope

text-to-cad is a local development tool: agent skills and `cad`, one package that holds the
library models import and the `cad` command, which build, view and export CAD models on your own
machine. Everything below runs as you, with your files.

**Who builds and reads.** A model is built by its script's own worker: a process the script's run
starts (the library, in the script's own process, whether `cad run` or any Python ran it) with the
Python the script runs in, and keeps warm for that script's next runs. A document's file (an `.xbf`, a
STEP) is read by its own reader, a process the command that reads it starts; a check or an export that
needs the CAD kernel runs in that reader's kernel process, which the reader starts. Where no worker or
reader can be had, the caller builds or reads in its own process. Each runs as the process that started
it, inside whatever sandbox that process is in. `cad run` makes the environment it runs a program in
itself, with uv, the network included (cad, and the packages its `--with` and a script's `# /// script`
block name, from wherever they point); where a sandbox refuses that, the command says to run it once
outside the sandbox or with its permission.

**The doors.** A worker, a reader and the viewer service (below) are each reached through a door, a named
pipe with a pair of pipes per connection, that only you can open (on Windows, a loopback port and a token
in a file only you can read). The doors live in one folder (`CAD_RUNTIME_DIR`, by default
`cad-engine` in `$XDG_RUNTIME_DIR`, else in a temporary folder that is yours alone (on macOS
the system's per-user one, else `$TMPDIR`),
else `/tmp/cad-<uid>`), the same one for a process inside an agent's sandbox and one outside it, by
design. A client refuses a folder that another user owns or that others can write to. A worker and a
reader stay alive for whoever asks next: every later run of the same script, or read of the same file,
with the same Python and release reaches the one alive. So a run inside a sandbox that can open those
doors can be built, or read, by a worker or a reader a process outside it started, with that process's
rights, outside the sandbox.

**The viewer service.** One viewer service on your computer serves the viewer's pages and the CAD app's
MCP endpoint (below); it builds nothing and reads and exports no document (its pages read a file
themselves), and a request an earlier release sends to
have it build, export or read is refused in one line. It starts only when asked (`cad viewer`; the CAD
app an agent app starts, `cad mcp`, starts none), and runs with the rights of the process that started it. A shell inside a sandbox that can open its
door has it act with those rights: open a page of any file by its path, hand over the page token (below),
write cad's settings and what `cad push` and `cad clone` keep in cad's state folder, update cad now (as
`cad update` does), stop it. It makes no environment for anyone: a request an earlier release sends to
have it make one (an integration's, or the one `cad run` makes for a program) is answered as any request
it does not know. So the boundary is your user account, not the sandbox.

**The viewer and the MCP endpoint.** The viewer service serves the viewer and
the CAD app's MCP endpoint over HTTP on `127.0.0.1` (port 3245 unless you name
another; when another program holds it, the next free port, which your
installation keeps and names in `cad status`). Every route needs one of three
credentials, all made from one token:

- **The token** is yours, not one viewer's: made once, kept in a file only you
  can read in cad's data folder (`engines/token`), and served by the viewer service at
  every start, through updates, until you rotate it. No URL carries it,
  and only `cad viewer --api-only --json` prints it, for the development
  client's proxy. Your own clients read it through the viewer service's door and send
  it as a Bearer header.
- **A link** is what every URL text-to-cad prints or opens carries (`cad_show`'s,
  `cad viewer`'s, the page it opens in your
  browser): `?token=` with an expiry and the token's signature of it. It works
  until you rotate the token (`cad server --rotate-token`, which ends every link
  and every session at once), as a Jupyter server's URL token does; the token is
  kept in cad's data folder and survives restarts, reboots and updates, and so do
  links. Every link of one token is the same text, whenever it is printed (its
  expiry is one fixed date, the start of the year 3000), until the token is rotated. It stays in the page's address (a page opened without one is given
  one), so the address copied into another browser on this machine opens the
  same page. A link works only from this machine: the viewer service listens on
  loopback (unless you bind another `--host`, below) and refuses any other Host. It never leaves in a Referer
  (every page is sent `Referrer-Policy: no-referrer`). A page's
  **Copy link** copies that link. The CAD app `cad mcp` serves has none; a card
  an earlier release's relay opens on the viewer's `/mcp` asks the viewer for it
  through its tunnel, with a capability that already reaches everything a link
  does, so this widens nothing.
- **The session cookie** is what a browser is given for a link it opens:
  HttpOnly, SameSite=Strict, one name for every port of this host, holding the
  token's signature of its own expiry, never the token. It lasts 30 days from
  its last use: every page load renews it, and so does any request once it is a
  day old. It is what lets a reloaded page get the link for its address.
  A browser sends a cookie to every port of the host it was set for, so this
  one also goes to any other program that answers on a port of this host and
  that your browser opens a page of: a known limit, which the checks below
  narrow but do not close.

The viewer service checks a link or a cookie by signing it again, so it keeps no
sessions: links and cookies outlive a restart, a reboot, a port that moved and
an upgrade. `cad server --rotate-token` replaces the token once you say yes (it
asks; `--yes` where it cannot), and with it every link and every session made
before: it writes the new token, and the running viewer service takes it at once,
closing every event socket a page opened with one of them. A server
of 0.11.11 or earlier reads its token only as it starts, so it takes the new one
when it restarts. Behind the credentials:

- A Host check refuses DNS rebinding.
- A request the cookie alone admits must come from the viewer's own pages or
  from you (the browser says which in `Sec-Fetch-Site`), so another site, or a
  page on another port of this host, cannot use it from the browser. A program
  that was sent the cookie (above) is not a browser, and can.
- A state-changing request also needs a custom header, so a cross-site form or
  fetch cannot make one.
- No route answers with CORS headers, so another site can make the browser
  send a request but never read the answer.
- A WebSocket is not held to that rule, so the page's event socket
  (`/api/events`) holds to one of its own: a browser's handshake must come from
  the viewer's own origin (its `Origin`, which no page can set, is the address
  the request was made to), besides the Host check and the credential every
  route takes. It is never a way to change anything: it says what changed.

**The credentials are the boundary.** Whoever holds the token, a link, or a session cookie can read any CAD file on your machine by its path, list
folders, export, and use every Viewer action. So keep links private: treat a
link, and the address of an open CAD page, as you would a password for your
files on this computer. Do not bind
a non-loopback `--host` unless you mean to offer exactly that to everyone who
can reach the port: `cad viewer` says where it listens then, and `cad status` after.

**A preview of parameters runs code and writes nothing.** No page route writes a
model's code: a value a person tries in the viewer's Parameters tab goes to the agent
in a prompt, and the agent sets it in the code. The tab asks for the model at its
drafts (`POST /api/documents/<id>/preview`), behind the same
Host check, guard header and credentials as every route that changes something. Its body is
`{"values": {name: number}, "page": token}` (64 KiB at most; `page` 1 to 64 letters,
digits, `-` and `_`) and its path names a document id: no path, no text the viewer service runs.
The values are checked against what a run of the script recorded: the worker
that recorded the parameters must still be live; each value a finite number of its
parameter's kind (an integer parameter takes an integral one), within the range the
script declares for it; each parameter a `xbf.param` of the model's own script whose
default is a plain numeric literal (one declared in another module, or whose default
is an expression, is refused); and the script's bytes on disk the ones its last run
read, each recorded position still spelling the recorded value (`script_changed`,
`no_worker` otherwise). Then the model's own script is run in that worker with those
numbers in place of its declared defaults, to build the one model on screen. It writes no file and changes
no document, record or cache: what it built is held in memory under an unguessable id
(`<id>~preview-<16 hex digits>`) told only to the page that asked, read at the
document's read routes alone (no export, picture or listing), and let go after
two minutes unread. So whoever holds a credential can run a model's own code at other
values in range, without writing; they cannot
write anything, pick the code run, or read another page's preview without its id. The
work is bounded as a run's is: one preview builds per document at a time, a newer
request replaces the one waiting, and the viewer service holds at most two per page and
sixteen in all.

**The route that updates cad.** The update button's `POST /api/local/update` is behind the
same Host check, guard header and credentials as every route that changes something. Its body is
`{}` or `{"dismiss": <a number>}` (1 KiB at most): it names no release, index, path or command. It
asks the viewer service what `cad update` asks: the newest release there is, from
the package index uv already uses, never an older one; or it marks a
failed attempt put away in the update's record. So whoever holds a credential can have cad update
itself now, as it would by itself, and nothing more.

**The route that sends feedback.** The feedback dialog's `POST /api/feedback` is behind the same
Host check, guard header and credentials as every route that changes something. Its body is the person's report,
`{kind, message, email?, language?, alert?, screenshots?, include_context}` (5,933,440 bytes at most, what one request
on AWS can carry: up to three images the person added, which the page keeps to 4 MiB together), and the viewer service forwards it to `api.texttocad.dev/v1/feedback` with its own release,
platform and agent app unless the person left them out. It names no URL, path or file the service reads: the service
sends what the page wrote and what it knows of itself, and answers with what the API said. So whoever holds a
credential can send the project a report, as the person can, and nothing more. `cad.fun` answers the same route the
same way for a signed-in account (a read-only token too, counted as its other requests are), with its release and
nothing of the person's computer; a visitor of a shared document cannot send one.

**The CAD app in agent hosts.** The agent's verb tools (`cad_inspect`, `cad_snapshot`, `cad_export`, `cad_dfm`) run
the `cad` command of their name, with the call's arguments as its options, in a process of their own from the agent's
folder: they read and write what that command run in the agent's shell would, a file by an absolute path, and nothing
more. The page's own tools (`cad_sync`, which also carries its answer to the
agent's screenshot, and `cad_http`, its requests of the viewer's routes) need a
capability, the user's: a random key in a file in cad's state folder only that user can read, the same for every
`cad mcp` and host connection of theirs, so a view a chat app draws again after a restart still connects. The CAD
app delivers it in tool-result metadata alone, which
MCP Apps hosts keep out of the model's context. The CAD app refuses a call without it
before anything routes the request, but the app's own code (`GET /app`), the same for every install: no host is
trusted to keep the page's tools from the model. The key guards against the model, not against the user's own
programs, which can read the file; one that leaks stays good until the file is removed, and removing it ends every
view's key (a view then asks for its launch again, `cad_resume`, which hands the key where every launch does).
Agents reach none of the viewer's routes, and a launch's document read (the file's path, a model's producers
and parameters) rides in the result's UI-only metadata beside the capability, never in what the model reads. Every
session's requests reach the viewer service's one router, the
browser page's, with the same checks; what is a session's own (its usage counts, its agent's folder) goes
with its requests, and what the router shares runs as no session (its watcher, its reads every request joins). One
viewer service's export jobs are every page's and view's: a socket or a sync hears of a job only where it names its id. The
page answers only messages from its host's window. What it keeps of a
document's files (by the document's id, the file's name and its version, in the frame's own store, under one
bound) is what the viewer service sent it, nothing more.

**Files from others.** A STEP, xbf, GLB, STL, 3MF, DXF, URDF, SRDF, KiCad board or
schematic written by someone else is untrusted input. A command reads an `.xbf` or a STEP in
its reader, a process of its own, and the viewer's page reads a file in your browser; each bounds its work: assembly, node and block expansion, archive
unpacking, and buffer reads. A KiCad board or schematic is read by the page itself, in a Worker held to a deadline;
the viewer service reads of one only the names of the sheets it names (and `cad push`, to share a board, the names of its 3D models), and sends the page only its project's
KiCad files: a sheet outside the schematic's folder only where its hierarchy names it and it is a KiCad sheet the page
opens by its path anyway, never a file of another kind a sheet names nor a link to one. It fetches nothing a file
names over the network. An export of a KiCad board to a STEP or a GLB puts in the private 3D library
kicad-cli reads only the models the board names that are STEP files inside the board's own folder, KiCad's
installed 3D library and the folders `CAD_KICAD_3DMODELS` names, every symlink followed first (a name that is
a place, `${KIPRJMOD}/...` or an absolute path, kicad-cli reads itself). A name is
checked against those folders as text before any file system call is made for it, and one that is a
network share (`\\server\share`), a device (`\\?\`, `\\.\`) or drive-relative is refused outright, on
every platform: on Windows, opening a share would offer its server the person's credentials. A board
names at most 512 distinct models, each STEP at most 64 MiB and all of them at most 512 MiB.

**The install command.** `curl -fsSL https://texttocad.dev/install.sh | sh` (on
Windows `irm https://www.texttocad.dev/install.ps1 | iex`) runs, as you, with no sudo
and nothing asked:

- `install.sh` or `install.ps1`, served by texttocad.dev over HTTPS. Where uv is
  missing, or too old and cannot update itself, it downloads and runs uv's own
  installer from `astral.sh`.
- `install.py`, downloaded from texttocad.dev and run with uv's Python. Where no
  `cad` is installed, or the one there does not start, it installs PyPI's newest
  release of `cad` with `uv tool install`, and where cad's folder is then not on the
  PATH, it runs uv's own `uv tool update-shell`, which adds it to your shell profile
  (on Windows, your user PATH); `UV_NO_MODIFY_PATH` stops that, and a cad that runs
  the command sets it. A `cad` that is installed and starts is brought up to date
  where a person ran the command, by that cad's own `cad update`: PyPI's newest
  release, at once. Where cad ran the command, cad is left as it is.
- `cad plugin install`, run by the cad that is now installed: code from the `cad`
  package on PyPI, not from texttocad.dev. Where that cad has no such command (0.11.12
  and 0.11.13), or cad could not be installed, `install.py` runs the newest release's
  instead, which uv downloads from PyPI and runs without installing it (`uv tool run
  ... cad@latest plugin install`). Then, last, the installed cad's own `cad plugin
  update auto on`, which turns the plugin's automatic updates on (below) and runs
  nothing. `install.py` never runs `cad plugin update` otherwise, nor `cad setup`.
- What `cad plugin install` does: it takes the plugin from this repository's `latest`
  branch on GitHub and, in each agent app it finds, runs that app's own command-line
  program (`claude`, `codex`, `gemini` and the rest) to install or update it there,
  or copies the skills into the agent's own skills folder. Those programs run as you,
  with everything they can do. It removes what earlier releases left there, among
  them the CAD server they wrote into Claude Desktop's config (keeping a `.bak`).
  It changes nothing else: `cad plugin update auto`, which `install.py` turns on, is
  what makes cad, each time it is newer than the release the plugin is up to date
  for, however it got newer (below), run `cad plugin install`, the same code, again,
  once; a run that did not go well in every app it found keeps no release as up to date.
- One report, only where the run fails with no working cad: the stage that failed,
  an exit status, the operating system and processor type and uv's version, sent to
  `api.texttocad.dev` under a random id made for that run and kept nowhere.
  `DO_NOT_TRACK=1` turns it off, and a run cad started sends one only where cad had
  told the person what it sends ([docs/install.md](docs/install.md#what-it-sends)).

It starts no server. To read the scripts first, take the copies attached to a
release on GitHub and check them against the release's `SHA256SUMS`; they install
the newest release, not that one.

**Automatic updates.** A cad installed globally with uv (`uv tool install cad`) installs
new releases by itself, a new major version too, unless you turn that off with `cad update
auto off`: by itself, in the background, once no `cad` command is running and no page of its viewer is
in view, or at once when you ask (`cad update`, the viewer's update button). At most once an hour, in
the background, a cad process (never one inside an agent app's sandbox) starts a check that asks PyPI
(its index page for `cad`, `pypi.org/simple/cad/`, the page uv installs from) which release is newest, leaving out every release we yanked there,
and asks `api.texttocad.dev/v1/notices` for the project's notices, which are text it shows and
never runs (releases 0.11.12 to 0.11.18 ask `api.texttocad.dev/v1/releases` instead, and
releases before them `api.texttocad.dev/v1/versions`). PyPI's answer only says that there is
something newer. When it does, cad, by that check or when you ask, has your own
uv, with your uv's settings, find and download the newest release (`uv tool run --from
cad@latest`, into uv's cache), waits until nothing of cad is in use, stops its viewer and runs `uv tool upgrade cad` on its
own environment, which replaces cad's files where they are with the newest release the package
index uv uses holds, never one yanked there; then it checks that it runs and starts its viewer
again. It names no release and sets no limit: what your uv would install for `cad` is what is
installed. It never installs an older release, and leaves uv's record of the install as it is,
so a range you gave uv there (`uv tool install "cad<0.13"`) still holds, but for one that only keeps
cad below a major version (`cad<1`, as cad 0.11.18 and earlier wrote it), which the update replaces
(`uv tool install --upgrade cad`) when a new major is out; a cad you pinned
to a release is left alone, and so is one pipx or pip installed, which you update the way you
installed it. A typed `cad update` does the same, at once. It is what you could run
yourself, so whoever can write cad's environment can change what `cad` runs, as always. Then, where `cad plugin update auto` is on, the
viewer service of the newer cad (however it got newer: by itself, by `cad update`, or by an
install by hand) runs its own `cad plugin install` once, unattended: code of the cad
just installed, which fetches the plugin from GitHub and runs each agent app's own
command-line program, as a typed `cad plugin install` does (above). It downloads no script
and runs nothing from texttocad.dev. A run that fails is tried again an hour or more
later, at most three runs for one release, and one still running after 15 minutes is
stopped, by its own thread a minute later where a step of it never came back. One such
run goes at a time. So with automatic updates on, whoever controls the `cad` project on PyPI or this
repository's `latest` branch can run code as you. `api.texttocad.dev` decides nothing of it
for these releases: it only carries the notices.

**What else installs by itself.** The CAD app's server line in Codex's plugin
(`uvx ... cad@<release> mcp`) installs nothing: uv fetches that release into its cache, and
it starts no viewer and leaves any global cad alone. The hosted install command is still downloaded from texttocad.dev and run
unattended in two places. Releases 0.11.12 and 0.11.13 run it as their `cad plugin
update`, which their server runs once after cad got newer, where `cad plugin update
auto` is on: nothing shipped later can change that, and it ends when that cad has
updated. And a computer that the updater of 0.10.0 to 0.11.11 brought to this release
runs it where our install command or an earlier release's update had put our plugin
there, and otherwise installs cad itself the same way. On those computers,
whoever controls `texttocad.dev` can run code as you too. Run that way the command
updates no cad that works: where cad is missing or does not start it installs PyPI's
newest `cad`, where the cad there has no `cad plugin install` it runs PyPI's newest
`cad` from uv's cache for that one step, and the plugin it installs, like the one `cad
plugin install` installs, is `latest`, the newest of all.

### What we treat as a vulnerability

- Reaching the viewer service, its files or its actions without the token, a link or
  the session cookie, or taking one of them, from another origin, another
  local user, or a file you open.
- A file from someone else that reads, writes or runs anything beyond what
  opening, viewing, exporting or snapshotting it should. This includes a file
  that makes cad do unbounded work or hold unbounded memory.
- A press in the viewer that runs a file. A project's page lists every file in
  its folder, and one cad does not show is handed to an app: an editor found on
  the computer, or the operating system's own handler only for the kinds of
  file it is listed for (text, PDFs, images, other CAD tools' files), never for
  code and never for a kind it does not know.
- A page route that writes a model's code; a parameters preview that writes
  anything, runs a script whose bytes are not the ones its last run read, or shows
  another page or a verb what it built.
- An MCP tool that the model can use to act as the CAD app's page, or a frame
  that can act as its host.
- A way to publish to PyPI or the install branches (`latest`, `claude-plugin`,
  `codex-plugin`) other than a merged release, or to change what texttocad.dev
  serves as the install scripts (it is built from the `release` branch, which only
  a release writes).
- A way to make cad install, by itself, anything but a release of `cad` from
  PyPI and the plugin from this repository's `latest` branch, or to make it move
  to an older release than the one that ran.
- `api.texttocad.dev`: anything beyond its documented behaviour (version feed,
  consented analytics, the reports people send), including a way to make the feed name a release it should
  not.
- The hosted service (`cad.fun`, [apps/hosted](apps/hosted/README.md)):
  a way to read an account's documents without its sign-in, or a shared document without its
  link, or one its owner has not shared; to act for an account
  without its sign-in or a token it made, or to sign a person's browser in to an
  account not theirs; to make it keep or log a token, a code or a
  secret; to reach another account's documents, bytes or events from it; or to make its pages fetch
  from another origin. What an account puts in its documents is its own claim about them: a way for it to reach
  another account, or to take the service down, is in scope; changing one's own is not. So is a way to act for an
  account an operator suspended, or to read what it shared.
  Content shared on it that breaks its rules is no vulnerability: report it to contact@cad.fun
  ([ABUSE.md](apps/hosted/ABUSE.md)).
- `cad` sending the account's credential anywhere but the origin it belongs to: a
  personal token in `CAD_TOKEN` goes to the configured remote alone, a sign-in to the
  origin it was made with, either only over https or to this computer itself (plain
  http only to `localhost`, `127.0.0.0/8` or `[::1]`), and never along a redirect to
  another origin. A link to another host that `cad clone` is given is fetched with no
  credential at all.
- `cad login` telling the remote more of this computer than it says it does. Starting a
  sign-in, it sends the computer's name and `cad` with its version, and nothing else of
  the computer; the hosted service shows them, with the city, country and address the
  request came from, on the page where the person approves the sign-in, so they can tell
  one that is not theirs. They prove nothing (a computer names itself as it likes): the
  code the terminal shows is the check. A way to make that page show them as anything but
  text, or to make the service keep them past the answer or the code's 10 minutes, is a
  vulnerability.
- `cad build --remote`, or a verb given a document's link, sending the remote more than
  it says, or writing here anything but what the command names. A remote build sends the
  one script's text, its name in the account and the model to build, and no other file of
  its folder; the document it keeps is the script's own, or the one the command names
  (`--out`), never one the script's code names alone; a verb on a link sends its options,
  and the JSON of a file one of them names (`--job`, `--annotation`, `--measurements`, a
  `--display` file), and reads no other file of this computer's. What the task wrote is
  read from its short links with no credential of the account's, and written only at the
  path the command names, never where the remote's answer says.
- A document that `cad clone` writes outside the folder it names, or whose files make a
  command later run in that folder, which the person did not choose to run, run code: a
  version control's folder (`.git` and the like, which `git status` reads) or a
  repository's bare form is refused, whatever origin served it, and the clone itself runs
  and builds nothing. It writes only the assets of the document's kind (the same closed list
  `cad push` sends by) and, beside a model's `.xbf`, the source its build record names,
  each file byte for byte: a document that lists anything else -- a file the record does not
  name or of other bytes than it holds, a hidden file or folder, a file Python, a loader or
  Windows runs without reading it as text (a name ending in `.pyc`, `.pyo`, `.so`, `.pyd`,
  `.fwork`, `.dll`, `.dylib`, `.pth`, `.exe`, `.com`, `.bat`, `.cmd` or `.ps1`, or under a
  `__pycache__`: an extension module is imported ahead of the `.py` of its name, and Windows
  runs a program or a script of the current folder ahead of the one on `PATH` that `cad`,
  `uv` or `python` typed there means), a file Python runs at start-up
  (`sitecustomize.py`, `usercustomize.py`), an agent's instructions (`AGENTS.md`,
  `CLAUDE.md` and the like) -- each name compared by one recipe of `cad push`'s, the
  service's and the page's too (its compatibility form, ASCII letters in any case) -- is
  refused whole, and nothing is written. Two paths one file where a system compares names
  without their case are refused too, by one key the sender, the service and the page use
  alike (each segment in that form, in Unicode's lowercase). A folder of the source with an
  `__init__.py` is imported ahead of a `.py` of its name, and a module named like one of
  Python's own (`json.py`) ahead of that one: code to read like any other. A model's source
  is the code of whoever shared it: any command the person then runs in that folder runs
  it -- a test runner, an install from its dependency files, and the printed `cad build`,
  which first installs what the script's header and the project's `pyproject.toml`,
  `uv.lock`, `uv.toml` or requirements name, from wherever they point (a package index, a
  URL; a packaged project built by its own build backend), before the model's code runs.
  The clone says so; and that the source matches the build record proves only that its
  files are the ones a record, also written by whoever shared it, names: its code and those
  files are the person's to read before running anything there. Reading a build record never touches
  a path outside the folder it is judged against, and never reads anything but a regular
  file: not on clone, not in `cad inspect`, not in `cad push`.
- A file that `cad push` uploads that the person did not choose to publish: a push holds
  the file and the assets its viewing reads, by one closed list per kind of document,
  whatever a project or a reference in a file names; and, of a model, unless the person says
  `--no-source`, its source: exactly what made it, each file its `.xbf`'s build record names
  (its script, its modules, the files its build read, its project's dependency files)
  inside its project -- found from the `.xbf`, and from its script only where that is there
  with the bytes the record holds; a checkout's root or a project the viewer has, wherever
  it is (at a mount point, over one, a disk's root that is one), never the home folder or a
  folder over it; else the deepest folder holding them, never a disk's root, a mount point
  nor a folder over one -- whose bytes are the ones the record holds for it, less what the project's
  ignore rules skip (`.gitignore`, `info/exclude`, `$XDG_CONFIG_HOME/git/ignore` and every
  `core.excludesFile` that `/etc/gitconfig` (or `GIT_CONFIG_SYSTEM`), the person's and the
  repository's configuration name, `export-ignore`, another repository inside it; a file
  the index holds goes, as `git ls-files` lists it; a system configuration git keeps
  elsewhere, such as Git for Windows' beside the program, is not read), a hidden file, a
  file of more than one name, two files one where a system compares names without their
  case (both), and a name a clone refuses (a file a loader or Windows runs unread among
  them, left out and said). A file of git's those rules come from that cannot be
  read sends no source at all. A record names any path it likes: one outside the project is
  never read, so an `.xbf` from elsewhere can send no file but one whose bytes its maker
  already knew. Each file of the source is listed before anything is uploaded, on every
  push. Each file is judged as the file it would read: through a link (or a folder reached
  through one) only to a file inside the project that is itself on the list (a source file
  never through a link), read once, never waiting on a pipe or reading a device, and sent as
  the bytes it was judged by or not at all. The list is of names and kinds: a file of a
  listed suffix whose contents are a script is not looked into, and is written as that
  kind's file. A shared document's link shows it as its last push left it: a later push
  changes what anyone with the link reads, so a push to a document that is shared already is
  held to the same yes as a share, and one with `--no-source` leaves its readers no source.
  Deleting the document (`cad delete LINK`, or its page) ends its link for everyone.

Out of scope: what someone who already has your token, a link or
your session cookie, or already runs code as you, can do; and effects on your
own machine that you start yourself, such as building your own script.

## Reporting a Vulnerability

Report it privately:

1. Use the repository's **Security tab → Report a vulnerability**
   (GitHub Security Advisories).
2. Do **NOT** open a public issue or pull request for a security
   vulnerability.
3. Include a description, reproduction steps, and potential impact. A small
   file or command that shows the effect is the most useful. Do not run
   automated scans or load against `api.texttocad.dev`.

We aim to acknowledge reports within 48 hours and provide a fix timeline
within 7 days. We ask that you give us time to address the issue before
disclosing it publicly.

## Supported Versions

Only the latest release is supported. No older versions receive security
fixes; update to the newest tagged release to stay covered.

| Version | Supported |
|---------|-----------|
| latest  | Yes       |
| older   | No        |
