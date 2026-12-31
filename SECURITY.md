# Security Policy

## Scope

text-to-cad is a local development tool: agent skills and `cad`, one package that holds the
library models import, the `cad` command and the server that builds, views and exports CAD models
on your own machine. Everything below runs as you, with your files.

**The server.** One warm server daemon on your computer does the building,
viewing and exporting. It starts only when asked (`cad server start`, or the CAD
app an agent app starts). Its clients reach it through its door, a named pipe with
a pair of pipes per connection, that only you can open (on Windows, a loopback
port and a token in a file only you can read). The door lives in the servers'
folder (`CAD_ENGINE_DIR`, by default
`cad-engine` in `$XDG_RUNTIME_DIR`, else in a temporary folder that is yours alone (on macOS
the system's per-user one, else `$TMPDIR`),
else `/tmp/cad-<uid>`). The client and the daemon refuse a folder that
another user owns or that others can write to. A shell inside an agent's
sandbox that can open the door builds with the server's own rights, outside
the sandbox -- in the Python its build names, too: a script's worker runs the
interpreter the script was launched with; and the packages a `cad run` names
(its `--with`, a script's `# /// script` block) the server installs with uv,
the network included -- by design (the door is how a sandboxed agent reaches
the server), so the boundary is your user account, not the sandbox.

**The viewer and the MCP endpoint.** The server serves the viewer and
the CAD app's MCP endpoint over HTTP on `127.0.0.1` (port 3245 unless you name
another; when another program holds it, the next free port, which your
installation keeps and names in `cad server status`). Every route needs one of three
credentials, all made from one token:

- **The token** is yours, not one server's: made once, kept in a file only you
  can read in cad's data folder (`engines/token`), and served by the server at
  every start, through updates, until you rotate it. No URL carries it,
  and only `cad viewer --api-only --json` prints it, for the development
  client's proxy. Your own clients read it through the server's door and send
  it as a Bearer header.
- **A link** is what every URL text-to-cad prints or opens carries (`cad_show`'s,
  `cad viewer`'s, a build's `view:` line, the page it opens in your
  browser; none behind a proxy of your own, below): `?token=` with an expiry and the token's signature of it. It works
  until you rotate the token (`cad server --rotate-token`, which ends every link
  and every session at once), as a Jupyter server's URL token does; the token is
  kept in cad's data folder and survives restarts, reboots and updates, and so do
  links. Every link of one token is the same text, whenever it is printed (its
  expiry is one fixed date, the start of the year 3000), until the token is rotated. It stays in the page's address (a page opened without one is given
  one), so the address copied into another browser on this machine opens the
  same page. A link works only from this machine: the server listens on
  loopback (unless you bind another `--host`, below) and refuses any other Host. It never leaves in a Referer
  (every page is sent `Referrer-Policy: no-referrer`). A page's
  and a CAD app card's **Copy link** copy that link; the card asks for it
  through its tunnel, with a capability that already reaches everything a link
  does, so this widens nothing.
- **The session cookie** is what a browser is given for a link it opens:
  HttpOnly, SameSite=Strict, one name for every port of this host, holding the
  token's signature of its own expiry, never the token. It lasts 30 days from
  its last use: every page load renews it, and so does any request once it is a
  day old. It is what lets a reloaded page get the link for its address.

A server checks a link or a cookie by signing it again, so it keeps no
sessions: links and cookies outlive a restart, a reboot, a port that moved and
an upgrade. `cad server --rotate-token` replaces the token once you say yes (it
asks; `--yes` where it cannot), and with it every link and every session made
before: it writes the new token, and the running server takes it at once. A server
of 0.11.11 or earlier reads its token only as it starts, so it takes the new one
when it restarts. Behind the credentials:

- A Host check refuses DNS rebinding.
- A request the cookie alone admits must come from the server's own pages or
  from you (the browser says which in `Sec-Fetch-Site`), so another site, or a
  page on another port of this host, cannot use it.
- A state-changing request also needs a custom header, so a cross-site form or
  fetch cannot make one.
- One cross-origin case is answered, and only that one: a request whose
  `Authorization` header carries a link, and that request's
  preflight, get CORS headers for the origin that sent it, so a CAD card whose
  host carries none of its calls back can read the server from its sandbox
  (`cad_server.viewer.engine_app`). A browser never sends that header by itself, so
  only a page already holding the link can; no credentials header is ever sent,
  so the session cookie never rides a cross-origin read. A link in a URL, the
  cookie, your own token and `/mcp` get no CORS headers.

**Behind a proxy of your own** (a container, a remote IDE: a deployment where the person is never on the
server's machine), `CAD_VIEWER_URL` in the server's environment names the address your proxy serves the
viewer at, an http or https origin with an optional path (`https://cad.example.com/cad-viewer`; a query,
a fragment or a user name is refused when the server starts to serve). Every page address text-to-cad
then prints or opens is at that address and carries **no link**: a build's `view:` line, `cad serve`'s,
`cad viewer` (and its `--json`, which then names no `token`), `cad_show`'s and a CAD app card's page. So
nothing handed to a person, a chat or a log is a credential, and your proxy must supply one: it admits
the person by its own login and sends the server the token (`engines/token`; read it per request, and a
rotation needs no restart) as a Bearer header, on loopback. The setting changes nothing else: the server
listens where it did, the token is the same, and it admits the same credentials; only `cad viewer
--api-only --json` prints the token, as before. Whatever your proxy forwards, whoever it admits can do
what a link can, so let through only what you mean to offer. Behind the setting, `GET /api/v1/local/link`
issues no link (`{}`): a page's own **Copy link** and the address it keeps carry no token, only its bare
address under the deployment's origin and sub-path.

**The credentials are the boundary.** Whoever holds the token, a link, or a session cookie can read any CAD file on your machine by its path, list
folders, export, and use every Viewer action. So keep links private: treat a
link, and the address of an open CAD page, as you would a password for your
files on this computer. Do not bind
a non-loopback `--host` unless you mean to offer exactly that to everyone who
can reach the port.

**The one route that writes code.** A model's Parameters Save in the viewer
(`POST /api/v1/documents/model/<id>/parameters`) is the one page route that
writes a file the server later runs as Python: the model's own script, which it
then builds again. It is behind the same Host check, guard header and
credentials as every route that changes something. Its body is
`{"values": {name: number}}` (64 KiB at most) and its path names a document id:
it never carries a path or text. The server writes only what a run of the script
told it:

- Only numbers: each a finite number of its parameter's kind (an integer
  parameter takes an integral one), within the range the script declares for it,
  and written in the server's own spelling (an integer's digits; a float rounded to
  six decimals, in the shortest text that reads back as it). A value is never
  written as the text it was sent as.
- Only where a run recorded: the bytes of a `model.param` default that is a plain
  numeric literal, at the position the script's last run recorded, in that model's
  own script. A parameter declared in another module, or whose default is an
  expression, is never written, nor is any other byte of the file.
- Only after checking the bytes: the worker that recorded those positions must
  still be live, the script's bytes on disk must be the ones that run read, and
  each position must still spell the recorded value; otherwise nothing is written
  (`script_changed`, `no_worker`). The file is replaced at once, its mode kept, only
  while it still holds the bytes that were checked, and a build that fails at the new
  values puts the old bytes back unless the file was changed meanwhile, which is
  left as it is.

So whoever holds a credential can change a model's declared numbers within their
declared ranges and have the script's last run built again, which runs that
script's own code as it ran before. They cannot pick the file, write any other
file, or add or change code.

**Its preview runs code and writes nothing.** Before a Save, the Parameters tab asks
for the model at its drafts (`POST /api/v1/documents/model/<id>/preview`), behind the
same Host check, guard header and credentials. Its body is `{"values": {name: number},
"page": token}` (64 KiB at most; `page` 1 to 64 letters, digits, `-` and `_`): no path,
no text the server runs. The values are checked exactly as a Save's are (the live
worker, the parameter's kind and range, the script's bytes against its last run's),
and the model's own script is then run in that worker with those numbers in place of
its declared defaults, to build the one model on screen. It writes no file and changes
no document, record or cache: what it built is held in memory under an unguessable id
(`<id>~preview-<16 hex digits>`) told only to the page that asked, read at the
document's read routes alone (no export, envelope, pose or version), and let go after
two minutes unread. So whoever holds a credential can run a model's own code at other
values in range, as a Save would, without writing; they cannot
write anything, pick the code run, or read another page's preview without its id. The
work is bounded as a run's is: one preview builds per document at a time, a newer
request replaces the one waiting, and the server holds at most two per page and
sixteen in all.

**The route that updates cad.** The update button's `POST /api/v1/local/update` is behind the
same Host check, guard header and credentials as every route that changes something. Its body is
`{}` or `{"dismiss": <a number>}` (1 KiB at most): it names no release, index, path or command. It
asks the server what `cad update` asks: the newest release there is, from
the package index uv already uses, never an older one; or it marks a
failed attempt put away in the update's record. So whoever holds a credential can have cad update
itself now, as it would by itself, and nothing more.

**The route that sends feedback.** The feedback dialog's `POST /api/v1/feedback` is behind the same
Host check, guard header and credentials. Its body is the person's report, `{kind, message, email?,
language?, alert?, screenshots?, include_context}` (24 MiB at most: up to three images the person added, 5 MiB
each), and the server forwards it to
`api.texttocad.dev/v1/feedback` with its own release, platform and agent app unless the person left
them out. It names no URL, path or file the server reads: the server sends what the page wrote and
what it knows of itself, and answers with what the API said. So whoever holds a credential can send
the project a report, as the person can, and nothing more.

**The CAD app in agent hosts.** The page's own tools (`cad_sync`,
`cad_capture_reply` and `cad_http`, its requests of the viewer's routes) need a
capability, one for each host connection. The server delivers it in tool-result metadata, which
MCP Apps hosts keep out of the model's context; to Cursor, which hands its card no result
metadata, in the metadata of the tool that opens the card (`cad_show`), which Cursor hands the
card and keeps out of what its agent reads of the tool. The server refuses a call without it
before anything routes the request: no host is trusted to keep the page's tools from the model.
Agents reach none of the viewer's routes.
The page answers only messages from its host's window.

**Files from others.** A STEP, xbf, GLB, STL, 3MF, DXF, URDF, SRDF, KiCad board or
schematic written by someone else is untrusted input. The server reads it in separate
processes (a KiCad file off its request threads, its refill in KiCad's own process) and bounds its work: assembly, node and block expansion, archive
unpacking, and buffer reads. It fetches nothing a file names over the network. The 3D models a KiCad
board names are read only as STEP files, and only inside the board's own folder, KiCad's installed 3D
library and the folders `CAD_KICAD_3DMODELS` names, every symlink followed first; any other file a board
names is shown as missing, and the page asks for a model's mesh by an id, never by a path. A name is
checked against those folders as text before any file system call is made for it, and one that is a
network share (`\\server\share`), a device (`\\?\`, `\\.\`) or drive-relative is refused outright, on
every platform: on Windows, opening a share would offer its server the person's credentials. A board
names at most 512 distinct models, each STEP at most 64 MiB and all of them at most 512 MiB.

**Machines watched.** A page can ask the server to watch a machine tool's controller at an address
the person types (`POST /api/v1/machines`, `cad_server/machines`): the server then connects to that
host and port, on the person's network, from the person's computer. Only the authenticated page can
ask (the door and the change header, as for every change), only the three schemes are taken
(`mtconnect://`, `linuxcnc://`, `grbl://`), at most eight at once, and every answer is bounded
(4 MiB from an agent, 64 KiB a line from linuxcncrsh, 4 KiB a GRBL report). The readers never command
a machine: an MTConnect agent is asked its `probe` and `current`, linuxcncrsh its `get`s (never `set
enable`), and GRBL its real-time status query alone. What a controller answers is untrusted input,
parsed as data and shown as text.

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
  Sent only where the person turned telemetry on (`cad telemetry on`, or
  `CAD_TELEMETRY=1`); `DO_NOT_TRACK=1` always stops it, and a run cad started sends one
  only on a yes cad keeps ([docs/install.md](docs/install.md#what-it-sends)).

It starts no server. To read the scripts first, take the copies attached to a
release on GitHub and check them against the release's `SHA256SUMS`; they install
the newest release, not that one.

**Automatic updates.** A cad installed globally with uv (`uv tool install cad`) installs
new releases by itself, a new major version too, unless you turn that off with `cad update
auto off`, and only at two moments: as its server starts, or when you ask (`cad update`, the
viewer's update button). At most once an hour, in the background, cad asks PyPI
(its index page for `cad`, `pypi.org/simple/cad/`, the page uv installs from) which release is newest, leaving out every release we yanked there,
and asks `api.texttocad.dev/v1/notices` for the project's notices, which are text it shows and
never runs (releases 0.11.12 to 0.11.18 ask `api.texttocad.dev/v1/releases` instead, and
releases before them `api.texttocad.dev/v1/versions`). PyPI's answer only says that there is
something newer. When it does, cad, at its server's next start or when you ask, has your own
uv, with your uv's settings, find and download the newest release (`uv tool run --from
cad@latest`, into uv's cache), stops its server at once and runs `uv tool upgrade cad` on its
own environment, which replaces cad's files where they are with the newest release the package
index uv uses holds, never one yanked there; then it checks that it runs and starts the server
again. It names no release and sets no limit: what your uv would install for `cad` is what is
installed. It never installs an older release, and leaves uv's record of the install as it is,
so a range you gave uv there (`uv tool install "cad<0.13"`) still holds, but for one that only keeps
cad below a major version (`cad<1`, as cad 0.11.18 and earlier wrote it), which the update replaces
(`uv tool install --upgrade cad`) when a new major is out; a cad you pinned
to a release is left alone, and so is one pipx or pip installed, which you update the way you
installed it. A typed `cad update` does the same, at once. It is what you could run
yourself, so whoever can write cad's environment can change what `cad` runs, as always. Then, where `cad plugin update auto` is on, the
server of the newer cad (however it got newer: by itself, by `cad update`, or by an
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
(`uvx ... cad@<release> mcp`) runs `uv tool install cad`, PyPI's newest, where the
computer has no global cad. The hosted install command is still downloaded from texttocad.dev and run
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

- Reaching the server, its files or its actions without the token, a link or
  the session cookie, or taking one of them, from another origin, another
  local user, or a file you open.
- A file from someone else that reads, writes or runs anything beyond what
  opening, viewing, exporting or snapshotting it should. This includes a file
  that makes the server do unbounded work or hold unbounded memory.
- A Parameters Save that writes anything but a number at a
  position a run recorded in a model's own script, or writes when the script's
  bytes are not the ones that run read; a preview that writes anything, runs a
  script whose bytes are not the ones its last run read, or shows another page
  or a verb what it built.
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
