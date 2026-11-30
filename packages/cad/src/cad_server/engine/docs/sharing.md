# Sharing

A page of [the engine's documentation](../README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

`cad share` puts a file on the web for anyone with its link to open in the hosted viewer, and to download, with no
sign-in. A share is of one file, named by its canonical path, and is two things under one id: the view, what its page
reads -- a model's, an `.xbf`'s or a STEP's file itself, any other file's view bundle (**View bundle**) -- and its
files: the file itself and the assets its viewing reads, never code (**Assets, never code**). A model is shared by its
`.xbf`, its document (**Document lifetime**), and its share is that file alone. `cad import` writes a share's files
into a folder, a model's `.xbf` there at once with nothing run; the share's link then names that copy wherever cad
takes a document.

```bash
cad share arm.xbf --yes        # the first time on a computer: the person's yes, kept
cad share status               # on or off, agreed or not, and this computer's live shares with their links
cad share off                  # every share refused, --yes or not, until `cad share on`
cad share delete arm.xbf --yes # the share of a file this computer shared
cad share delete 'https://cad.fun/<id>#delete=<secret>' --yes
cad import https://cad.fun/<id> arm # its files written into ./arm, its file the library's; it runs nothing
```

FILE is turned into the file's canonical path (`ids.canonical`) before anything else: a path read from the folder
the command runs in, a document id (which the command takes too) the file the engine names by it (`inspect`'s `build` query: a model's `.xbf`, a
file's own path), a share's link this computer's copy of it (**A share's link names this computer's copy**). A
model's script is refused in one line that says to share the model's `.xbf`, which running the script writes
(`wrong_type`, exit 2). The same file is the same share wherever it is named from; a file that moves is another
file, and shares to a link of its own.

## What goes, where, for how long

- **What.** Its files (**Assets, never code**, below) and its view: a model's or an `.xbf`'s `.xbf`, a STEP's
  file, which the hosted viewer reads as the viewer does (the same bytes as its files hold: nothing more travels); an
  STL's, a GLB's or a 3MF's mesh; a DXF's file, which the hosted viewer draws as the viewer does (the same bytes
  as its files hold); a URDF's or an SRDF's files, which its page resolves itself (`sharing.robot_files`: each at
  `files/` and its path among the share's files, the same bytes as its files hold; its view's manifest names the
  description, `document.file`, and what the page needs to find each file it names), never a robot a server resolved; a KiCad board's or schematic's project files its page
  plots itself, the board and its `.kicad_pro`, a schematic's every sheet and its project file (`sharing.kicad_files`:
  each at `files/` and its path among the share's files, the same bytes as its files hold, so nothing more travels;
  its view's manifest names the document's own file, `document.file`), never a plot; a board in 2D (its 3D is a GLB
  of its own, `cad export BOARD board.glb`, shared as a file of its own). The picture a page kept (`thumbnail.png`) is left out of the view: it may be of an
  earlier version. A folder and a script are refused in one line each.
- **Where.** The share service, `https://cad.fun`, which keeps everything of a share encrypted (AES-256-GCM)
  under a key it derives from the share's id, and keeps neither the id nor the key. The id is the link's: whoever
  has the view link can open the model and download it: a model's, an `.xbf`'s or a STEP's file from its page's
  exports, which write the file as it is; any other file's files from the files' link, `<view link>.zip`.
- **Who.** Anyone with the view link. No account, no sign-in.
- **For how long.** 7 days after the last share. The same file shared again from the same computer is the same
  share: the link stays, the 7 days start again, and only the files that changed travel.
- **Delete.** The delete link removes it, from any computer and any browser; `cad share delete FILE` removes
  a share this computer made; asked first, as every command that destroys is (`--yes` where nobody can be asked).
  An expired share is deleted by the service. Either way what the share kept in the file's folder of cad's cache
  goes too (**What is kept**).
- **Off.** `cad share off` keeps the person's no: every share is refused until `cad share on`. Shares made
  before stay until they expire or are deleted.

The first share on a computer is refused without `--yes`, in lines an agent passes on to the person (what goes --
for a model its `.xbf` alone, for a file document the file itself and the files it draws from (a KiCad project's,
with how many), which anyone with the link can download, and its view --, the folder the files go from and each one's
path there, each file left out, that which files go is judged by their names and kinds and never by what they hold,
of a model what its `.xbf` names of its code (**What a model's .xbf says**), where,
who can open it, for how long, how to delete it), naming the same command with `--yes`
(`confirmation_required`, exit 2, with `next`). `--yes` keeps the agreement, and later shares need none. Sharing
turned off is refused even with `--yes` (`declined`, exit 1).

## Assets, never code

What a share holds among its files is one closed list by document kind (`sharing.ASSETS`): the file itself and the
assets its own viewing reads, each by its suffix (a KiCad library table by its name). A file of any other kind is left
out, and said (`Left out, not a design file of it`), whatever names it -- a model's build closure, a project's folder,
a reference inside a file -- and the command refuses a share whose files would hold one before anything is sent
(`sharing.forbidden`). Code above all: no `.py`, no script, no notebook leaves the computer through `cad share`.

**A model**, or any `.xbf`: the `.xbf` alone, at its own name, from its folder. The build closure it holds
(**Build closure**) names its script, its modules and the files its build read; none of them goes. Its share is the
model as its last run made it, which an import reads as any `.xbf` with nothing run, and which the hosted viewer reads
in the page; its pack is any size: a file larger than a pack goes on into the next (**The packs**). A model whose
script or a module was modified after it was last made -- the `.xbf`'s time, or, where a live worker of the running
engine holds the model and its last run is later, that run's (a run that takes the `.xbf` whole, its key the model's,
writes nothing) -- goes as that run made it, in one line naming those files and `cad run` of its script, which makes it
again (`--json`'s `edited`). Nothing is refused for it: the share holds no code for the `.xbf` to disagree with.

**A file document**: the file itself, at its own name.

**A robot description** (a URDF, an SRDF): the file, its mesh files (each `<mesh filename>` of its visuals and
collisions, resolved as the viewer resolves one -- a path, `package://` -- of a mesh format the viewer knows), and an
SRDF's URDF with that one's, each at its path under the files' root, by a KiCad project's rule (below): the nearest
folder over the description that is a project the viewer has or a checkout's root, else the deepest folder that holds
them, never the home folder or one over it, nor a disk's root. So a ROS package goes as it is laid out (`urdf/arm.urdf`
and `meshes/`, under the checkout that holds it). A file outside the root is left out, and said. An SRDF that pairs with
no URDF is not shared: it has nothing to show, and `cad share` says why in the engine's words.

**A KiCad board or schematic**: the file itself and the design files an import needs to open it and work on it in
KiCad, each at its path under the files' root: the nearest folder over the file that is a project the viewer has (the
library's `projects`) or a checkout's root (it holds a `.git`), else the deepest folder that holds them, never the
person's home folder or a folder over it, nor a disk's root (a file that no other folder holds is refused in one line,
naming the two ways to share it: a folder of its own, or its folder opened as a project):

- of a board, its project file (`<board>.kicad_pro`) and its custom rules (`.kicad_dru`) beside it, its project's
  footprint and symbol libraries -- `fp-lib-table` and `sym-lib-table` and each library they list there (a
  `.pretty`'s footprints, `.kicad_mod`; a `.kicad_sym`; a legacy `.lib` with its `.dcm`) -- and the 3D model files its
  footprints name in the project (`${KIPRJMOD}`'s, a variable the project defines, a path: STEP, VRML or IGES), a VRML
  name with the STEP beside it, which the viewer's 3D draws;
- of a schematic, every sheet of the hierarchy it is drawn in (from its project's root sheet, which a sheet shared
  on its own is drawn from too), the root's project file, its `sym-lib-table` and its project's symbol libraries;
- never a library of KiCad's (`${KICAD9_FOOTPRINT_DIR}`, `${KICAD9_3DMODEL_DIR}`, a variable the project does not
  define, a model KiCad's 3D library holds): an installed library, which an importer's KiCad has; nor the person's own
  settings of the project (`.kicad_prl`), a note, or a script that made the footprints, which no list names;
- a file outside the root, and one the project names that is gone, left out and said.

Never: an installed library, or a version control's file -- one in a `.git`, `.hg`, `.svn`, `.bzr`, `_darcs`, `.jj`
or `.pijul` folder or a Fossil checkout's database, however a system spells the name (any case, the dots and spaces
Windows drops, an NTFS stream, HFS+'s ignored code points, `GIT~1`) -- which is left out and said
(`sharing.controlled`): imported, it would make a later command in that folder, `git status` among them, run what its
settings name. The `HEAD` of a repository's bare form is no asset of any kind.

**What is judged is the file that would be read.** A file joins a share by its path in it (the path its document
names it by, under the files' root) and by the file that path reaches, every segment resolved -- a link, a Windows
junction, a folder reached through one: both must be inside the root and on the list (`sharing.asset`, which also
takes no path with a hidden segment, one that begins with a `.`). So a link goes, at its own path and with the bytes
of the file it points to, only where that file is a design file of the document inside the project (a footprint
library linked in from a folder of the project, a package's mesh folder that is a link into its workspace's sources);
any other is left out and said, `Left out, a link to a file that is not a design file of it inside the project (a
share takes a link only to one): <path> (to <its file's path in the project>)`, or `(to outside the project)`, which
names nothing outside it. A library folder that is a link out of the project is that one line, none of its files
listed. The file the person names is judged by the file it reaches too: `<FILE> is a link to a file that is no STEP:
share the file it names, by its own name` (`wrong_type`). Each file is opened once, never through a link at its last
segment and never waiting on a pipe or reading a device (`Left out, not a file but a pipe, a device or a socket,
which no share reads`), checked to be the file its path reached when it was judged, and read for its SHA-256; what is
uploaded is those bytes, checked again as they are packed, or nothing (`<path> changed while it was shared: share it
again`). A robot's view is its files themselves (`sharing.robot_files`: **View bundle**), so a mesh its files leave
out -- outside the project, named by a path that leaves it, a link out of it or to a file of another kind, a pipe --
its view leaves out too, said once in the files' line and in its manifest (`leftOut`), and its page refuses the robot
as it refuses one whose mesh is missing, naming the mesh and why it was left out. The robot's page on the engine reads
every file the engine reads of it (**Wire format**: **A robot's files**): what a share holds is decided only as it is
shared.
A share's files are 4 GiB at most in all, what an import writes.

What the list promises, and what not: it is a rule of names and kinds, never of contents. No file goes whose name is of
no listed kind -- no `.py`, script, notebook, settings, instructions or key -- however a project, a closure or a link
names it; a file whose name is of a listed kind goes whatever its bytes are (a `tool.py.step` is a STEP to it), and an
import writes it as that kind's file, which nothing cad does runs. A hard link is a file like any other: it cannot be
told from the file it shares its bytes with.

**What a model's .xbf says.** The share carries the file's own bytes, and the `.xbf` holds its build closure as
pointers and digests (law 1), so anyone with the link can read in it: the release, format and code digest of cad that
built it, the versions of build123d, OCP and the material libraries, the Python version, the system and the
architecture; its script's path and the model's function; each module's path with a digest of what the model reaches in
it, and the names of the bindings, functions and classes it reaches there (`symbols`), each with a short digest of its
value; each file its build read, by path, with a digest of its bytes (and a text's font by its family, style, the
font it resolved to and that one's digest). Every path is relative to the `.xbf`'s folder, so none names the folder it
lies in, but a file read outside it is named by the way there (`../../home/me/data/hole.json` from a project outside
the home folder names the person; one on another Windows drive is its absolute path). The document itself holds the
names of its parts and elements, spelled from the model's functions and features (law 9), and its parameters' names,
values and ranges (law 30). It holds no source, no line, no input's contents, no host's name, no user's name but in
such a path, and no time: the file's header date is a constant (`document.WRITTEN_DATE`). The first share's
agreement says this in one line.

## Where each step runs

1. The command turns FILE into the file's path and gathers its files (**Assets, never code**); of a model, it reads
   the closure its `.xbf` holds for the code modified since the model was made (the engine's `model_info`, for a live
   worker's last run), which it says.
2. The command holds the file's lock in cad's cache: one `cad share` of a file at a time. Another says so in a
   line, waits for it 60 seconds at most, then is refused in one.
3. The running server writes the bundle into the file's folder in cad's cache (`{"op": "bundle"}`, `api.bundle`),
   over the one it wrote there last: only what that bundle lacks is asked of the engine, so sharing a file again costs
   what changed. Of a model, an `.xbf`, a STEP or a DXF it writes nothing and names the document, as its page names it
   (refusing an `.xbf` that is no document cad wrote); the command makes its view itself, a manifest and the file
   (`sharing.kernel_files`, **The view**). A model made again meanwhile has its file read again.
4. The command takes the view's files (a bundle's as its `manifest.json` lists them), packs the files the share lacks, the view's
   and its own, and uploads the packs and then the share's manifest in its own process, never through the server or a
   worker, so an agent app's sandbox sees the connection and its network rules apply. Proxies are taken from the
   environment, as `urllib` takes them. A connection that cannot be made, or an answer that is not the service's (a
   proxy's refusal, with no JSON `error`), is said in one line: the network here does not reach the share service, and
   a sandbox that limits hosts must allow its host. An answer of the service's cut off part way (the connection closed
   or reset after its status came, or a body short of its length) is said as that, in one line: try again.
5. The agreement, the setting, each share in its file's entry of the library and the file's folder are written by
   the running server for the command (`{"op": "share"}`), as every change of the library is, and as `cad update auto`
   has its switch written, since a sandboxed shell may write neither the state folder nor the cache; with none
   answering, the command writes them itself.

Its requests, and `cad import`'s, are ones a person asks for by name (law 17): nothing else in cad reaches the service,
and nothing shares again on its own: a build changes no share until `cad share` runs again.

## Importing

`cad import LINK [FOLDER] [--json]`, `cad share`'s match: LINK a view link, a files' link (`<origin>/<id>.zip`), or a
share's id at the service `CAD_SHARE_URL` names. The command downloads `<origin>/<id>.zip` in its own process, as `cad
share` uploads, and writes its files into FOLDER, by default `./<name>`, the folder the zip holds. A FOLDER that is there and holds
anything is refused (`invalid_argument`), before anything is downloaded. Every entry is refused that would land
outside it -- an absolute path, a `..`, a drive, a backslash, a NUL or any other control or invisible character, a
link, anything but a file or a folder, a path twice (as any system compares names: in any case, composed or not, with
the dots and spaces Windows drops), an entry outside the zip's one folder, files the zip says are more than 4 GiB --
and so is the whole zip where it would write a version control's file (as `cad share` leaves out, the zip's one folder
named `.git` too, and a repository's bare form at any depth, whoever served it), and a FOLDER in a version control's
folder or that would make its own one (`sharing.unsafe_folder`): a later command there, `git status`, a shell
prompt's, would run what their settings name. An import writes only what a share of its kind holds: the kind is told
from the files' names as the shared file is (`sharing.kind_of`, below), and the whole zip is refused, naming its first
entry of any other kind (`sharing.asset`: a hidden file or folder, a script, an agent's or an editor's settings, a
`README` or an agent's instructions file): `the share's files cannot be imported: it holds x/.claude/settings.json, which is no file
of a model's share (a share holds its file and that file's assets, never code, settings or instructions), so cad made
no such share; nothing was written`. A share whose files are of no kind this release shares (a later release's) is
refused the same way, naming its files, `cad update` and the browser its link opens in. Every file is written into a
folder made beside FOLDER, checked against its CRC-32 and the size the zip says, and moved in once all are whole,
never over a file put in FOLDER meanwhile, so a refused or broken zip leaves nothing. The share's manifest, which
names each file's SHA-256, is sealed under a key the command could open only with an AES-GCM it does not carry (the
standard library has none): the zip, which the service makes from that manifest's files, is what an import judges. A share the service holds no
more: "This shared model has expired or was deleted." (`not_found`).

It finds the file the share is of among them (`sharing.shared_file`): the one SRDF, else the one URDF, wherever it
lies under the share's root, else the one KiCad board, else the root of a schematic's hierarchy (the sheet beside a project file of its name,
else the one no other of its sheets draws: whichever of them was shared, it draws the same pages), else its one file,
a model's `.xbf` among them. It says what it wrote and that file; of a model, that the share holds no code: the `.xbf`
is the model as its last run made it, to open, inspect, measure and export, with nothing to build or run. It runs
nothing, and makes no project: the next step it prints is `cad viewer FOLDER/<file>`, which shows it as it was shared. The file the share is
of goes into the library with the link it came from (**What is kept**), written by the running server as a share is,
so that it is among the viewer's Recents and the share's link names it on this computer (**A share's link names this
computer's copy**); where it cannot, or the command could not tell which file that is, a line says so. `--json` is
one object: `local` (false), `folder`, `name`, `files` (`count`, `bytes`, `paths`), `file` (the shared file's path in
the folder, or null) and `next`.

**A share this computer made.** A link of a live share this computer's library holds (**What is kept**: that
service's origin and that id), whose file is still where it was shared from, is downloaded by no one: the command writes
nothing, FOLDER included (said where one is given), and says where its file is, which is where to work on it:
`arm was shared from this computer: it is /home/me/arm/XBF/arm.xbf. Nothing was downloaded; work there.` `--json`:
`local` (true), `name`, `file`, `ignored` (the FOLDER given, or null) and `next` (`cad viewer <file>`: the file is this
computer's own). A share of another service, one expired, or one whose file moved or went is no such share: its link
is downloaded as any other.

## A share's link names this computer's copy

Wherever cad takes a document -- the source of every verb (`cad snapshot`, `cad inspect`, `cad export`, a
check), a Quick Edit packet's `input` (and a job's), a ref's FILE, `cad viewer`'s FILEs and `cad share`'s -- a share's
view link, `<origin>/<id>` of the service `CAD_SHARE_URL` names or of `https://cad.fun`, names this computer's copy of
the share, so that a shared page's prompt reads here as a local page's does:

- **a share this computer made**: the file it shared under that link, by its entry in the library;
- **else an import of it**: the file of the import's the share is of, by its entry in the library, whose file is there; a
  model's `.xbf` is there with nothing run;
- **else** -- neither, or an import whose file is gone -- it is refused in one line, ``<link> is a shared model this
  computer has no copy of: run `cad import <link>`.`` (`not_found`, exit 2, with `next`).

A selector after the link, `<link>#<selector>`, is the same in the copy as in the share: `cad inspect
'https://cad.fun/<id>#head_shell/f:...'`. A link of another origin, or a files' link (`.zip`), is no document's name.
Nothing of it goes through the engine's knowledge of a model: the library's entries are this computer's own.

## What is kept

The settings' `share` section: `{"agreed": "<ISO time>"}`, and `"on": false` once turned off.

The library (`library.json` in the state folder, `cad_server.engine.library`), which this user alone may read or write
(0600 on POSIX), as it holds the shares' keys, and which the engine alone writes, as it writes every change of the
library (a command asks it to, and writes it itself only where none answers). A shared file is in it, its entry found
by the file's canonical path, and its entry's `shares` holds, by each share service's origin, its share there:

```json
{"path": "/home/me/arm/XBF/arm.xbf", "created": 1764000000.0, "opened": 1764000100.0,
 "shares": {"https://cad.fun": {"link": "https://cad.fun/<share id>", "write": "<write secret>",
                                "delete": "<delete secret>", "expires": "2026-12-01T10:00:00Z"}}}
```

`link` is the view link, `write` and `delete` the share's keys and `expires` its expiry as the service said it; the
entry's `path` is the file, which `cad import` of its link points at (**Importing**). What a command says of a share
is worked out from there: its delete link (`<link>#delete=<delete secret>`), and its file's id, kind and name from its path. A share past
its expiry goes from its entry as the library is written, and that file's next share is a new one; an entry whose
file is gone stays while a share of it is live, listed and deleted as any, and is never shared to again. A file
forgotten (the home's Remove) forgets its share's keys: its delete link still deletes it. A share whose entry holds no
keys is none. The id and the secrets are said only inside the links and in the library (and a view link a command was
given, said back where this computer has no copy of it): in no other line of any command, no log, no telemetry and no
file of the cache. The command is counted as any command is, nothing of the share.

An imported file is in it too: the file of the import's that the share is of (`sharing.shared_file`), its entry's
`imported` the share's view link it came from, which names it from then on (**A share's link names this computer's
copy**), so it is among the viewer's Recents. One entry holds a link: the latest import of it. Where the import could not
tell which of its files the share is of, none is in the library, and the command says so.

What a development build of 0.12 kept beside the library (`shares.json`, `forks.json`) is not read: those shares are
deleted by their delete links, and expire.

In the shared file's own folder of cad's cache, `documents/<id>/` (**The store**), beside what the cache keeps of the
file:

- `view/`: its view bundle as last shared, made only when the file is shared and written over at each share, the base
  the next share reuses; none of a model, an `.xbf` or a STEP, whose view is its file (one an earlier release wrote
  is a leftover, which `cad cache prune` removes).
- `stored.json`: where each file of the share's last commit lives, the view's and its own, by the SHA-256 of its
  bytes, `{"share": "<hex SHA-256 of the share id>", "files": {"<sha256>": [["<pack id>", <offset>, <length>],
  ...]}}`: the share named by a hash of its id, never the id. One of another share, or one that cannot be read, is
  none: every file is sent.
- `share.lock`: held by the `cad share` or `cad share delete` of the file that runs.

As a share is kept or dropped, these are removed from each folder that no live share's file names (a share deleted,
expired or never committed), but one whose lock a command holds; the rest of the folder stays. Nothing there is
needed: deleted, the next share makes the bundle again and sends every file, and keeps its link, whose keys are the
library's.

## What it prints

The view link, the files' link (`Files:`, a file document's: a model's, an `.xbf`'s and a STEP's page offers the file
itself), the delete link, the expiry and one line of what travelled: the file's name and kind, its files and its view
(`its .xbf, which the viewer reads as its view`, `the file itself and its view`), the files and bytes uploaded this
time, the view's and its own, and, sharing it again, the share's whole size (`2 files changed, 67.4 KiB uploaded (4.0
MiB in all)`, or `nothing changed, nothing uploaded (4.0 MiB in all)`); then the folder its files go from and each
file's path there, as its zip holds them (`Its files, from /home/me/arm/XBF: arm.xbf`), a line for each kind of file
left out (`Left out, outside the project: ...`, `Left out, no longer on the disk: ...`, `Left out, a version
control's file ...`, `Left out, not a design file of it (a share holds no code): ...`, `Left out, a link to a file
that is not a design file of it inside the project ...`, `Left out, not a file but a pipe, a device or a socket ...`)
and, of a model, the line of its code changed since its last run.
`--json` is one object: `view`, `zip` (null for a model, an `.xbf` or a STEP), `delete`, `expires`, `id`, `again`
(the same link as before), `document` (`id`, `kind`, `name`, `path`), `files` (its files: `count`, `bytes`, `file` --
the shared file's path among them --, `root`, the folder they go from, `paths`, each one's there, and `left_out`, each
`path` and `reason` -- `outside`, `gone`, `name`, a name no share takes, `control`, a version control's file,
`kind`, of no kind a share of it holds, `link`, with `to`, its file's path under the root or null for one outside it,
or `special`, a pipe, a device or a socket), `edited` (a model's code modified since its last run, each by its path here),
`sent` (`what`, `parts`, this time's `files`, `bytes` and `packs`, `format`), `stored` (the share's `files` and
`bytes` as the service stores them) and `kept` (whether the library kept the share). `status --json` is `sharing`
(`on` or `off`), `agreed`, `service` and `shares` (each its `document`, `view`, `zip`, `delete`, `expires`); `delete
--json` is `deleted` (false where the service held it no more), `share` (its view link) and `document`.

## The protocol, as the command speaks it

`cad-share/2`. Every random value is from `secrets`, base64url without padding.

| Value | Form |
| --- | --- |
| share id | 16 random bytes, 22 characters (`[A-Za-z0-9_-]{22}`), drawn again while they begin with `-`, which a command line reads as an option: the capability, which the view link is |
| write secret | 32 random bytes, 43 characters: upload again |
| delete secret | 32 random bytes, 43 characters: delete |

The view link is `<origin>/<id>`, the files' link `<origin>/<id>.zip`, the delete link
`<origin>/<id>#delete=<delete secret>`. The origin is `https://cad.fun`; `CAD_SHARE_URL`, an http or https origin,
names another (a test's stand-in, a local run of the service), as `CAD_API_URL` names another receiver of telemetry.

**The view.** Of a model, an `.xbf`, a STEP or a DXF (`sharing.VIEWED_AS_FILE`): a `manifest.json` of the view
bundle's layout (**View bundle**, `view-bundle/1`) whose `document` names the document (its `kind` `xbf`, `step` or
`dxf`) and whose one file is the document a page reads, `document.xbf`, `document.step` or `document.dxf`: the shared
file itself, the same bytes as its entry among
the files, so the share's manifest says which file is the document to show and nothing more travels. Of any other
file: the bundle's `manifest.json`, and every file it lists but `thumbnail.png`, by its path in the
bundle: relative, `/` separated, with no empty, `.` or `..` segment, at most 1024 bytes; each a regular file inside
the bundle with the bytes its manifest says, or nothing is sent. The view names its document by the share's own id
for it (`sharing.document_of`, made from the share's id, the same in every commit of the share, so a page keeps what it
remembers of the model across them), never by this computer's (`ids.file_id`, a digest of the file's path, which
anyone with the link could test guesses of the person's folders against): the manifest's `document.id`, and the
structure's `path` and `id`, are written so as the files are sent; the bundle in the cache keeps the engine's. **The files.** The file itself and its assets
(**Assets, never code**), by their paths under the files' root, the same rules. 200,000 files at most over both.

**The packs.** Each file the share lacks (whose bytes `stored.json` does not hold for this share) as one gzip
member (RFC 1952: level 6, mtime 0, no file name), back to back in packs: the view's in the order a page reads them
-- `manifest.json`, `structure.json`, the other files at the bundle's root, the meshes (`parts/...`, `meshes/...`), then
the rest -- then its files, by their paths. Files of the same bytes
are one member, named twice (a mesh file's and the view's copy of it, a model's `.xbf` and its view's). A pack is closed at 4 MiB,
and a member that does not fit the room left goes on into the next, so a file of any size (a large `.xbf`) is the
ranges of as many packs as it needs. A pack's id is the lowercase hex SHA-256 of its bytes.

**`PUT /v1/shares/<id>/packs/<pack id>`**, 4 at a time as they close: `Authorization: Bearer <write secret>`,
`Cad-Delete-Hash: <lowercase hex SHA-256 of the delete secret's 43-character text>`, `Content-Length`, the pack as
the body. `201`. The share's first write makes its owner, which keeps the two hashes.

**`PUT /v1/shares/<id>`**, the commit: the same headers, `Content-Type: application/json`, and the share's
manifest: its `name` (a model's `.xbf`'s stem, else the file's name, 1 to 200 characters, no control character),
`entry` and `made` (the protocol's script that builds a model and what built it: `null`, since a share holds no
code), and its two maps, `view` and `files`, each file by its path with its bytes' SHA-256 and size and `at`, the
ranges of packs whose bytes, joined in order, are its member:

```json
{"format": "cad-share/2", "name": "arm", "entry": null, "made": null,
 "view": {"manifest.json": {"sha256": "<64 hex>", "bytes": 312, "at": [["<pack id>", 0, 240]]},
          "document.xbf": {"sha256": "<64 hex>", "bytes": 5242880, "at": [["<pack id>", 240, 4194064],
                                                                        ["<next pack id>", 0, 1052094]]}},
 "files": {"arm.xbf": {"sha256": "<64 hex>", "bytes": 5242880, "at": [["<pack id>", 240, 4194064],
                                                                    ["<next pack id>", 0, 1052094]]}}}
```

`201` (made) or `200` (replaced), `{"id", "expires", "bytes", "files"}`; the service then deletes the packs that
neither this manifest nor the one it replaced names. A `409` naming `missing` packs: the files in them are packed
and uploaded again, then the commit made again, twice at most. A `409` naming none (another commit replaced the
manifest meanwhile): committed again, once. A `403`, to a pack or the commit, is a share of that id that another
write secret made: the command makes a new share, new names and all, and sends every file, once.

**`GET /<id>.zip`**, an import's: its files, a model's `.xbf` alone, as a zip of one folder named for the share, made
by the service from their stored members (its `Cad-Share-Entry` and `Cad-Share-Made` headers, of a manifest's
`entry` and `made`, are absent: cad names neither). `404` for a share expired or deleted.

**`DELETE /v1/shares/<id>`**: `Authorization: Bearer <delete secret>`. `204` deleted, `404` none (it expired,
or was deleted), `403` a secret that matches neither of its hashes.

A `429` is waited out for its `Retry-After`, said once in a line: ten times at most for one request, two minutes
at most each. Every other answer is the service's refusal, `{"error", "hint"}` with its status (400, 401, 411,
413), said with both. The service keeps neither secret, only the SHA-256 of each one's text (its ASCII bytes,
never the bytes it decodes to; a bearer's is hashed the same way), and never the id: from the id alone it derives
the name it stores the share under and the key it seals each object with.
