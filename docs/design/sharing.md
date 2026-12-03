# Sharing

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

`cad share` puts a file on the web for anyone with its link to open in the hosted viewer, and to download, with no
sign-in. A share is of one file, named by its canonical path, and is its document's files: the file itself and the
assets its viewing reads (**A share's files**), which the hosted viewer reads as the viewer does, nothing made of them.
A model is shared by its `.xbf`, its document (**Document lifetime**), and with it, unless `--no-source` says not to,
its source: the files its build used, as its build record names them, inside its project (**A model's source**).
`cad import` writes a share's files and its source into a folder, a model's `.xbf` there at once with nothing run or
built; the share's link then names that copy wherever cad takes a document.

```bash
cad share arm.xbf --yes        # the first time on a computer: the person's yes, kept
cad share arm.xbf --no-source  # its .xbf alone, none of the code that made it
cad share status               # on or off, agreed or not, and this computer's live shares with their links
cad share off                  # every share refused, --yes or not, until `cad share on`
cad share delete arm.xbf --yes # the share of a file this computer shared
cad share delete 'https://cad.fun/<id>#delete=<secret>' --yes
cad import https://cad.fun/<id> arm # its files and source written into ./arm, its file the library's; it runs nothing
```

FILE is turned into the file's canonical path (`ids.canonical`) before anything else: a path read from the folder
the command runs in, a document id (which the command takes too) the file the viewer service names by it (`inspect`'s `build` query: a model's `.xbf`, a
file's own path), a share's link this computer's copy of it (**A share's link names this computer's copy**). A
model's script is refused in one line that says to share the model's `.xbf`, which running the script writes
(`wrong_type`, exit 2). The same file is the same share wherever it is named from; a file that moves is another
file, and shares to a link of its own.

## What goes, where, for how long

- **What.** Its files (**A share's files**, below), a model's source (**A model's source**), and in the share's
  manifest a pointer at the document among
  them (`sharing.document`: its kind, its name and its own file; of a robot, what its page needs beside them to find
  each file its description names). Its page reads those files as the viewer does: a model's or an `.xbf`'s `.xbf`,
  a STEP's file, an STL's, a GLB's or a 3MF's mesh, a DXF's drawing, each read in the page; a URDF's or an SRDF's
  files, which its page resolves itself, never a robot a server resolved; a KiCad board's or schematic's project files,
  which its page plots itself, never a plot; a board drawn as on any page, its Preview the bare board (its 3D with
  its parts' models is a GLB of its own, `cad export BOARD board.glb`, shared as a file of its own). Nothing is made of them on this computer, and its page never reads a model's
  source. A folder and a script are refused in one line each.
- **Where.** The share service, `https://cad.fun`, which keeps everything of a share encrypted (AES-256-GCM)
  under a key it derives from the share's id, and keeps neither the id nor the key. The id is the link's: whoever
  has the view link can open the model and download it: its files and its source from the files' link,
  `<view link>.zip`, and a
  model's, an `.xbf`'s or a STEP's file from its page's exports too, which write the file as it is.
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
for a model its `.xbf` and the source that made it, for a file document the file itself and the files it draws from (a
KiCad project's, with how many), which anyone with the link can open and download --, the folder the files go from and
each one's path there, each file left out, that which of its files go is judged by their names and kinds and never by
what they hold (a source file is read only to check its bytes against its build record), of a model that its source goes, for anyone with the link to read, build and edit, what it is, the folder
it goes from, each file's path there and each file of it left out (`--no-source` shares its files alone), or, where none
goes, what its `.xbf` names of its code (**What a model's .xbf says**), where,
who can open it, for how long, how to delete it), naming the same command with `--yes`
(`confirmation_required`, exit 2, with `next`). `--yes` keeps the agreement, and later shares need none: each of them
still lists its source, file by file, before anything is uploaded (**A model's source**). Sharing turned off is refused
even with `--yes` (`declined`, exit 1).

## A share's files

What a share holds among its files is one closed list by document kind (`sharing.ASSETS`): the file itself and the
assets its own viewing reads, each by its suffix (a KiCad library table by its name). A file of any other kind is left
out of its files, and said (`Left out, not a design file of it`), whatever names it -- a project's folder, a reference
inside a file -- and the command refuses a share whose files would hold one before anything is sent
(`sharing.forbidden`). The only code a share holds is a model's source (**A model's source**), which its page never
reads.

**A model**, or any `.xbf`: the `.xbf`, at its path under its project (**A model's source**), or, of one shared with
no source, at its own name, from its folder. Its share is the model as its last run made it, which an import reads as
any `.xbf` with nothing run, and which the hosted viewer reads in the page; its pack is any size: a file larger than a
pack goes on into the next (**The packs**). A model whose script or a module was modified after it was last made --
the `.xbf`'s time, or, where a live worker of the running viewer service holds the model and its last run is later, that run's
(a run that takes the `.xbf` whole, its key the model's, writes nothing) -- goes as that run made it, and of its source
only the files as that run read them (each edited one is left out, `changed`), in one line naming those files and `cad
run` of its script, which makes it again (`--json`'s `edited`). Nothing is refused for it.

**A file document**: the file itself, at its own name.

**A robot description** (a URDF, an SRDF): the file, its mesh files (each `<mesh filename>` of its visuals and
collisions, resolved as the viewer resolves one -- a path, `package://` -- of a mesh format the viewer knows), and an
SRDF's URDF with that one's, each at its path under the files' root, by a KiCad project's rule (below): the nearest
folder over the description that is a project the viewer has or a checkout's root, else the deepest folder that holds
them: a checkout or a project wherever it is (at a mount point, over one, a disk's root that is one) but never the home
folder or one over it; the deepest folder never a disk's root, a mount point nor a folder over one. So a ROS package goes as it is laid out (`urdf/arm.urdf`
and `meshes/`, under the checkout that holds it). A file outside the root is left out, and said. An SRDF that pairs with
no URDF is not shared: it has nothing to show, and `cad share` says why in the engine's words.

**A KiCad board or schematic**: the file itself and the design files an import needs to open it and work on it in
KiCad, each at its path under the files' root: the nearest folder over the file that is a project the viewer has (the
library's `projects`) or a checkout's root (it holds a `.git`), else the deepest folder that holds them, never the
person's home folder or a folder over it -- a checkout or a project may be at a mount point, over one, or a disk's root
--, while the deepest folder is never a disk's root, a mount point nor a folder over one (a file that no other folder holds is refused in one line, naming each way to share it that there
is: a folder of its own, and, of a mount point, that folder opened as a project or made a checkout):

- of a board, its project file (`<board>.kicad_pro`) and its custom rules (`.kicad_dru`) beside it, its project's
  footprint and symbol libraries -- `fp-lib-table` and `sym-lib-table` and each library they list there (a
  `.pretty`'s footprints, `.kicad_mod`; a `.kicad_sym`; a legacy `.lib` with its `.dcm`) -- and the 3D model files its
  footprints name in the project (`${KIPRJMOD}`'s, a variable the project defines, a path: STEP, VRML or IGES), a VRML
  name with the STEP beside it;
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
again`). A robot's page reads its files themselves, so a mesh its files leave out -- outside the project, named by a
path that leaves it, a link out of it or to a file of another kind, a pipe -- is said once in the files' line and in
the share's manifest (`leftOut`), and its page refuses the robot as it refuses one whose mesh is missing, naming the
mesh and why it was left out. The robot's page on the viewer service reads
every file the viewer service reads of it (**Wire format**: **A robot's files**): what a share holds is decided only as it is
shared.
A share's files are 4 GiB at most in all, what an import writes.

What the list promises, and what not: it is a rule of names and kinds, never of contents. No file goes among a
share's files whose name is of no listed kind -- no `.py`, script, notebook, settings, instructions or key -- however a
project or a link names it; a file whose name is of a listed kind goes whatever its bytes are (a `tool.py.step` is a
STEP to it), and an import writes it as that kind's file, which nothing cad does runs. A hard link is a file like any
other: it cannot be told from the file it shares its bytes with.

## A model's source

A model's share holds, beside its `.xbf`, the source that made it, unless `cad share --no-source` says not to: exactly
what its build used, as the build record its `.xbf` holds names it (**Build closure**; `previous.recipe`) -- its
script, each module of the project it imported, each file its build read (a font a text used is no file of it), and the
dependency files of its project (`pyproject.toml`, `uv.lock`, `uv.toml`, `requirements.txt` in the nearest folder over
its script that holds a `pyproject.toml` or a `.git`) --, each file whose bytes, read once, are the ones the record
holds for it, at its path under the project's root (`sharing.source_files`). So a share's source is what made its
document, and a record from elsewhere -- an `.xbf` someone sent, naming a file of the person's beside it -- can send no
file whose bytes its maker did not already know. The root is found from the `.xbf` and its script, never from the
other paths the record names, and from the script only where it is there with the bytes the record holds for it, so a
record cannot widen it with a script it names and does not hold (`sharing.source_root`): the nearest folder over both
that is a project the viewer has or a checkout's root, wherever it is (at a mount point, over one, a disk's root that is
one) but the home folder or one over it; else the deepest that holds both, never a disk's root, a mount point nor a
folder over one.
Where the script is not there as recorded, or only such a folder holds it with the `.xbf`, the root is the `.xbf`'s own
project (a checkout's root or a project over it, else its folder), and the script is left out as `gone`, `changed` or
`outside`. The `.xbf` goes at its path under the root too, so the share is one tree, as the project lays it out. Only a model has a source:
the viewer service knows what made a document only by an `.xbf`'s build record. A STEP, a mesh or a DXF a model declared names
no model, a KiCad file or a robot description no program, and an `.xbf` whose record names no script (a shape handed
over, a file another program wrote) none: each is shared as its files. A record of an earlier release, which holds no
bytes to check a file by, sends no source, said: run the model again to share it.

Left out, and said in the lines the share prints (`Of its source, left out, ...`):

- a path the record names outside the root, judged by its text alone and never touched (an absolute path, a drive, a
  UNC host, a way out of the root: an installed library, a file read from beside the project);
- a file gone, one reached through a link (a source file is never read through one), one that is no regular file (a
  pipe, a device: never waited on), and one of more than one name (a hard link, which may be a file outside);
- one changed since the run that made the model (`changed`, said with the `cad run` that makes it again) or of no
  bytes the record holds (`unrecorded`);
- a file Python, a loader or Windows runs without reading it as text (`executed`, `sharing.EXECUTED`): a name ending
  in `.pyc`, `.pyo`, `.so`, `.pyd`, `.fwork`, `.dll`, `.dylib`, `.pth`, `.exe`, `.com`, `.bat`, `.cmd` or `.ps1`, or
  under a `__pycache__` -- an extension module (`helper.cpython-313-x86_64-linux-gnu.so`) is imported ahead of the
  `helper.py` beside it, and Windows runs a program or a script of the current folder ahead of the `cad`, `uv` or
  `python` on `PATH` typed there, so the code that would run is not the code to read. What a source may hold is still
  code that runs ahead of something: a folder with an `__init__.py` is imported ahead of a `.py` of its name, and a
  module named like one of Python's own (`json.py`) ahead of that one;
- a name no import writes (`sharing.source_name`): a hidden segment (a `.env`, an editor's settings), a file Python
  runs at start-up (`sitecustomize.py`, `usercustomize.py`), an agent's instructions file (`sharing.UNSAFE_SOURCE`), a
  name Windows cannot hold (`aux.py`, a trailing dot or space), a version control's file or a repository's bare form,
  each name compared by one recipe the service and the page follow too (`sharing.name_key`: its compatibility form,
  `İ` and `ı` as `i`, ASCII letters in any case);
- two files one where a system compares names without their case (`parts.py` and `Parts.py`, `①.py` and `1.py`:
  `collides`), both, by the key the import, the service and the page use too (`sharing.collision_key`: each segment's
  `name_key` in Unicode's lowercase mapping);
- what the project's own rules skip (`cad._share.ignored`), read with no git, made to skip more than git where the
  two could differ, but for a system configuration it does not read (below):
  - in a checkout, what `git ls-files --cached --others --exclude-standard` lists: every `.gitignore` from the
    checkout's root down, `.git/info/exclude`, `$XDG_CONFIG_HOME/git/ignore` and every `core.excludesFile` that the
    system's configuration (`GIT_CONFIG_SYSTEM`, else `/etc/gitconfig`), the person's (`GIT_CONFIG_GLOBAL`, else
    `$XDG_CONFIG_HOME/git/config` and `~/.gitconfig`) and the repository's name, with the files they include
    (whatever their condition); a system configuration git keeps elsewhere -- Git for Windows' beside the program, a
    git built with another prefix -- is not read. With git's precedence, negations, its classes (`[[:digit:]]`, of
    ASCII), its matching of a name's UTF-8 bytes, its rule that a folder skipped is skipped whole, and names compared
    without their case where the repository's `core.ignorecase` says so; a file the index holds goes whatever ignores
    it, as git lists it (index versions 2 to 4, either object format);
  - in a checkout, besides, a file a global attributes file, its `.gitattributes` or `info/attributes` gives
    `export-ignore`, a macro's and a quoted pattern's among them, on it or a folder over it, as `git archive` leaves
    it out;
  - a file inside another repository in the project (a submodule, a checkout in a folder of it), which is that
    one's;
  - outside a checkout, its `.gitignore` files by the same rules, over the folders and files every template skips (a
    virtual environment, `__pycache__`, `node_modules`, `.env`, `.DS_Store`), these in any case;
  - no other ignore file, and nothing told from a file's contents. A file of git's those rules come from that cannot
    be read as git reads it (a configuration line git refuses, an index cut short, a `.gitignore` that is no UTF-8 or
    no regular file -- a pipe there is never waited on --, a `.git` file naming no folder) sends no source at all, said
    with the file and why, wherever the walk meets it.

Each file of the source is listed, with its root, before anything is uploaded, on every share that sends any. It goes
in packs of its own, after the files', so a page, which fetches its document's own file first and never the source,
reads none of it. A source is code: no import runs or builds it (**Importing**). A share made again with `--no-source`
holds no source from then on, but the service keeps the packs the commit it replaced named for one commit more, for a
page or a zip still reading it; `cad share delete` removes all of it at once.

**What a model's .xbf says.** The share carries the file's own bytes, and the `.xbf` holds its build closure as
pointers and digests (law 1), so anyone with the link can read in it: the release, format and code digest of cad that
built it, the versions of build123d, OCP and the material libraries, the Python version, the system and the
architecture; its script's path, the SHA-256 of its bytes and the model's function; each module's path with a digest of
what the model reaches in it and the SHA-256 of its bytes; each file its build read, by path, with a digest of its
bytes (and a text's font by its family, style, the font it resolved to and that one's digest); and its project's
dependency files, each by path with the SHA-256 of its bytes. It names no binding, function or class of its code.
Every path is relative to the `.xbf`'s folder, so none names the folder it lies in, but a file read outside it is named
by the way there (`../../home/me/data/hole.json` from a project outside the home folder names the person; one on
another Windows drive is its absolute path). The document itself holds the names of its parts and elements, spelled
from the model's functions and features (law 9), and its parameters' names, values and ranges (law 30). It holds no
line of code, no input's contents, no host's name, no user's name but in such a path, and no time: the file's header
date is a constant (`document.WRITTEN_DATE`). The agreement of a first share with no source says this in one line.

## Where each step runs

1. The command turns FILE into the file's path and gathers its files (**A share's files**), refusing an `.xbf` that
   is no document cad wrote (from its header and its last bytes: no kernel reads it) and an SRDF that pairs with no
   URDF; of a model, it reads the build record its `.xbf` holds for its source (**A model's source**) and for the code
   modified since the model was made (the viewer service's `model_info`, for a live worker's last run), which it says.
2. The command packs the files the share lacks and uploads the packs and then the share's manifest in its own
   process, never through the server or a worker, so an agent app's sandbox sees the connection and its network rules
   apply. Nothing is asked of the viewer service to make it, and two shares of one file at once are two commits, which the
   service orders (**The protocol**). Proxies are taken from the
   environment, as `urllib` takes them. A connection that cannot be made, or an answer that is not the service's (a
   proxy's refusal, with no JSON `error`), is said in one line: the network here does not reach the share service, and
   a sandbox that limits hosts must allow its host. An answer of the service's cut off part way (the connection closed
   or reset after its status came, or a body short of its length) is said as that, in one line: try again.
3. The agreement, the setting, each share in its file's entry of the library and where its files are in the file's
   folder of the cache are written by the running server for the command (`{"op": "share"}`), as every change of the
   library is, and as `cad update auto` has its switch written, since a sandboxed shell may write neither the state
   folder nor the cache; with none answering, the command writes them itself.

Its requests, and `cad import`'s, are ones a person asks for by name (law 17): nothing else in cad reaches the service,
and nothing shares again on its own: a build changes no share until `cad share` runs again.

## Importing

`cad import LINK [FOLDER] [--json]`, `cad share`'s match: LINK a view link, a files' link (`<origin>/<id>.zip`), or a
share's id at the service `CAD_SHARE_URL` names. The command downloads `<origin>/<id>.zip` in its own process, as `cad
share` uploads, and writes its files and its source into FOLDER, by default `./<name>`, the folder the zip holds, as
one tree, each at its path in the share. A FOLDER that is there and holds
anything is refused (`invalid_argument`), before anything is downloaded. Every entry is refused that would land
outside it -- an absolute path, a `..`, a drive, a backslash, a NUL or any other control or invisible character, a
link, anything but a file or a folder, a path twice (as any system compares names: in any case, composed or not, with
the dots and spaces Windows drops), an entry outside the zip's one folder, files the zip says are more than 4 GiB --
and so is the whole zip where it would write a version control's file (as `cad share` leaves out, the zip's one folder
named `.git` too, and a repository's bare form at any depth, whoever served it), and a FOLDER in a version control's
folder or that would make its own one (`sharing.unsafe_folder`): a later command there, `git status`, a shell
prompt's, would run what their settings name; nothing the import itself does runs or builds what it writes. An import
writes only what a share of its kind holds: the zip names
the file the share is of (its `Cad-Share-Document` header, the manifest's `document`'s `file`), whose kind is its
kind, and the whole zip is refused, naming its first entry that is neither an asset of that kind (`sharing.asset`) nor,
of a model, a name its source may hold (`sharing.source_name`, the rule `cad share` chooses by: a hidden file or
folder, an agent's or an editor's settings, an agent's instructions file, a file Python or a loader runs without
reading it as text, a file Python runs at start-up, a name Windows cannot hold): `the share's files cannot be imported:
it holds x/.claude/settings.json, which is no file of a model's share (a share holds its file and that file's assets,
and a model's source, which is what its build record names, byte for byte, never a hidden file, settings,
instructions, or a file Python or a loader runs unread or at start-up), so cad made no such share; nothing was
written`. A model's source is then held to the build record its
`.xbf` holds, where the files are written aside, before any is moved in (`sharing.checked_source`): each must be a file
the record names, at that path, of the bytes the record holds for it, or the whole import is refused, naming it (`it
holds x/lib/extra.py, which the build record of the document it is the source of does not name`, `..., whose bytes are
not the ones the build record ... holds for it`), and nothing is written; so what an import writes of a source is what
that record says made the document, and no other file. A share whose document is of no kind this release shares (a later release's), or a zip that
names none, is refused the same way, naming `cad update` and the browser its link opens in. Every file is written into a
folder made beside FOLDER, checked against its CRC-32 and the size the zip says, and moved in once all are whole,
never over a file put in FOLDER meanwhile, so a refused or broken zip leaves nothing. The share's manifest, which
names each file's SHA-256, is sealed under a key the command could open only with an AES-GCM it does not carry (the
standard library has none): the zip, which the service makes from that manifest's files, is what an import judges. A share the service holds no
more: "This shared model has expired or was deleted." (`not_found`).

It says what it wrote and the file the share is of, the one its zip names. Of a model with its source, it says
`Its source matches the build record arm.xbf holds: every file it names, byte for byte`, or, where the share holds not
all the record names, which (`not in the share`: a file left out where it was shared, such as one edited since; `outside
it`: a path outside the folder, judged by its text and never read); and then, as plainly, that the source is the code
of whoever shared it, that any command run in that folder runs it -- a test runner, an install from its dependency
files, and the printed `cad run`, which first installs what the script's header and the project's `pyproject.toml`,
`uv.lock`, `uv.toml` or requirements name, from wherever they point (a package index, a URL; a packaged project built
by its own build backend), before the model's code runs --, that its matching the record proves only that its files
are the ones a record, also written by whoever shared it, names, so its code and those files are to read before
running anything there, and that a package folder or a module named like one of Python's own runs ahead of the one
its name says. Of a model with no source, it says that the `.xbf` is the model as its last run made it, to
open, inspect, measure and export, with nothing to build or run. It runs nothing and builds nothing, and makes no
project: the next steps it prints are `cad viewer FOLDER/<file>`, which shows it as it was shared, and, of a model with
its source, `cad run FOLDER/<script>`, which builds it again, for the person to run once they have read its code.
Building again is theirs to ask for, never the import's. The file the share is of goes into the library with the link
it came from (**What is kept**), written by the running server as a share is, so that it is among the viewer's Recents
and the share's link names it on this computer (**A share's link names this computer's copy**); where it cannot, a line
says so. `--json` is one object: `local` (false), `folder`, `name`, `files` (`count`, `bytes`, `paths`: every path it
wrote), `file` (the shared file's path in the folder), `source` (null, or `count`, `paths`, `script` and `function`,
`differs`, each `path` and `why` -- `missing`, `outside` --, `run`, and `warning`, the words on running it) and `next`.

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
Nothing of it goes through the viewer service's knowledge of a model: the library's entries are this computer's own.

## What is kept

The settings' `share` section: `{"agreed": "<ISO time>"}`, and `"on": false` once turned off.

The library (`library.json` in the state folder, `cad._state.library`), which this user alone may read or write
(0600 on POSIX), as it holds the shares' keys, and which the viewer service alone writes, as it writes every change of the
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

An imported file is in it too: the file of the import's that the share is of (its zip's `Cad-Share-Document`), its
entry's `imported` the share's view link it came from, which names it from then on (**A share's link names this
computer's copy**), so it is among the viewer's Recents. One entry holds a link: the latest import of it.

What a development build of 0.12 kept beside the library (`shares.json`, `forks.json`) is not read: those shares are
deleted by their delete links, and expire.

In the shared file's own folder of cad's cache, `documents/<id>/` (**The store**), beside what the cache keeps of the
file, `stored.json`: where each file of the share's last commit lives, by the SHA-256 of its bytes, `{"share": "<hex
SHA-256 of the share id>", "files": {"<sha256>": [["<pack id>", <offset>, <length>], ...]}}`: the share named by a
hash of its id, never the id. One of another share, or one that cannot be read, is none: every file is sent. As a share
is kept or dropped, it is removed from each folder that no live share's file names (a share deleted, expired or never
committed); the rest of the folder stays. Nothing there is needed: deleted, the next share sends every file, and keeps
its link, whose keys are the library's.

## What it prints

Of a share that sends a source, first, before anything is uploaded: its source's root and each file's path there
(`Its source, from /home/me/arm: arm.py, lib/sizes.py, pyproject.toml`) and a line for each kind of its files left out
(on standard error, each line after the command's name, under `--json`). Then the view link, the files' link
(`Files:`), the delete link, the expiry and one line of what travelled: the file's name
and kind, its files (`its .xbf, which the hosted viewer reads as the viewer does`, `the file itself`, `the file itself
with 3 files of its project`), the files and bytes uploaded this time, and, sharing it again, the share's whole size (`2 files changed, 67.4 KiB uploaded (4.0
MiB in all)`, or `nothing changed, nothing uploaded (4.0 MiB in all)`); then the folder its files go from and each
file's path there, as its zip holds them (`Its files, from /home/me/arm: XBF/arm.xbf`), a line for each kind of file
left out (`Left out, outside the project: ...`, `Left out, no longer on the disk: ...`, `Left out, a version
control's file ...`, `Left out, not a design file of it: ...`, `Left out, a link to a file that is not a design file
of it inside the project ...`, `Left out, not a file but a pipe, a device or a socket ...`); of a model none of whose
source goes, why (`Its source does not go: ...`) or what of it was left out (`Of its source, left out, outside the
project: ...`, `Of its source, left out, changed since the run that made the
model ...; `cad run .../arm.py` makes the model again from them`); and the line of its code changed since its last
run. The line of what travelled says the source too (`its
.xbf, which the hosted viewer reads as the viewer does, and its source (3 files)`).
`--json` is one object: `view`, `zip`, `delete`, `expires`, `id`, `again`
(the same link as before), `document` (`id`, `kind`, `name`, `path`), `files` (its files: `count`, `bytes`, `file` --
the shared file's path among them --, `root`, the folder they go from, `paths`, each one's there, and `left_out`, each
`path` and `reason` -- `outside`, `gone`, `name`, a name no share takes, `control`, a version control's file,
`kind`, of no kind a share of it holds, `link`, with `to`, its file's path under the root or null for one outside it,
or `special`, a pipe, a device or a socket), `source` (null where none goes; else `count`, `bytes`, `root`, the
folder it goes from, `script`, its path there, `paths`, `left_out`, as the files', with `ignored`, what the project's
own rules skip, `nested`, inside another repository, `linked`, a file of more than one name, `changed`, other bytes than
the record's, `unrecorded`, none recorded, and `withheld`, why none of it goes, or null), `edited` (a model's code modified since its last run, each by its path here),
`sent` (`what`, this time's `files`, `bytes` and `packs`, `format`), `stored` (the share's `files` and
`bytes` as the service stores them) and `kept` (whether the library kept the share). `status --json` is `sharing`
(`on` or `off`), `agreed`, `service` and `shares` (each its `document`, `view`, `zip`, `delete`, `expires`); `delete
--json` is `deleted` (false where the service held it no more), `share` (its view link) and `document`.

## The protocol, as the command speaks it

`cad-share/3`. Every random value is from `secrets`, base64url without padding.

| Value | Form |
| --- | --- |
| share id | 16 random bytes, 22 characters (`[A-Za-z0-9_-]{22}`), drawn again while they begin with `-`, which a command line reads as an option: the capability, which the view link is |
| write secret | 32 random bytes, 43 characters: upload again |
| delete secret | 32 random bytes, 43 characters: delete |

The view link is `<origin>/<id>`, the files' link `<origin>/<id>.zip`, the delete link
`<origin>/<id>#delete=<delete secret>`. The origin is `https://cad.fun`; `CAD_SHARE_URL`, an http or https origin,
names another (a test's stand-in, a local run of the service), as `CAD_API_URL` names another receiver of telemetry.

**The files.** The file itself and its assets (**A share's files**), by their paths under the files' root:
relative, `/` separated, with no empty, `.` or `..` segment, at most 1024 bytes; 200,000 files at most, with the
source's. **The source**, a model's (**A model's source**), by its paths under the same root, by the same rule; no path
is among both.

**The packs.** Each file the share lacks (whose bytes `stored.json` does not hold for this share) as one gzip
member (RFC 1952: level 6, mtime 0, no file name), back to back in packs: the document's own file first, which its page
reads first, then the others by their paths; then, in packs of their own, the source's files by their paths, so no
pack holds both a file and source a page would have to fetch with it. Files of the same bytes are one member, named
twice. A pack is closed at
4 MiB, and a member that does not fit the room left goes on into the next, so a file of any size (a large `.xbf`) is
the ranges of as many packs as it needs. A pack's id is the lowercase hex SHA-256 of its bytes.

**`PUT /v1/shares/<id>/packs/<pack id>`**, 4 at a time as they close: `Authorization: Bearer <write secret>`,
`Cad-Delete-Hash: <lowercase hex SHA-256 of the delete secret's 43-character text>`, `Content-Length`, the pack as
the body. `201`. The share's first write makes its owner, which keeps the two hashes.

**`PUT /v1/shares/<id>`**, the commit: the same headers, `Content-Type: application/json`, and the share's
manifest: its `name` (a model's `.xbf`'s stem, else the file's name, 1 to 200 characters, no control character), its
`document` (`sharing.document`: its `kind`, the type's id; its `name`, its file's; its `file`, its path among the
files; and of a robot, where there is anything to say, `urdf`, an SRDF's URDF among the files, `packages`, each ROS
package's folder by its name, `references`, the file each reference by an absolute path names, and `leftOut`, each file
its description names that the share left out, with why), its `files`, each by its path with its bytes' SHA-256 and
size and `at`, the ranges of packs whose bytes, joined in order, are its member, and, of a model with its source,
`source`, its files the same way:

```json
{"format": "cad-share/3", "name": "arm",
 "document": {"kind": "xbf", "name": "arm.xbf", "file": "XBF/arm.xbf"},
 "files": {"XBF/arm.xbf": {"sha256": "<64 hex>", "bytes": 5242880, "at": [["<pack id>", 0, 4194304],
                                                                        ["<next pack id>", 0, 1052094]]}},
 "source": {"arm.py": {"sha256": "<64 hex>", "bytes": 2210, "at": [["<source pack id>", 0, 912]]},
            "pyproject.toml": {"sha256": "<64 hex>", "bytes": 310, "at": [["<source pack id>", 912, 241]]}}}
```

`201` (made) or `200` (replaced), `{"id", "expires", "bytes", "files"}`; the service then deletes the packs that
neither this manifest nor the one it replaced names. A `409` naming `missing` packs: the files in them are packed
and uploaded again, then the commit made again, twice at most. A `409` naming none (another commit replaced the
manifest meanwhile): committed again, once. A `403`, to a pack or the commit, is a share of that id that another
write secret made: the command makes a new share, new names and all, and sends every file, once.

**`GET /<id>.zip`**, an import's: its files and its source, as a zip of one folder named for the share, each at its
path in it, made by the service from their stored members, with `Cad-Share-Document`, the path of the file the share
is of among them (percent-encoded UTF-8). `404` for a share expired or deleted.

**`DELETE /v1/shares/<id>`**: `Authorization: Bearer <delete secret>`. `204` deleted, `404` none (it expired,
or was deleted), `403` a secret that matches neither of its hashes.

A `429` is waited out for its `Retry-After`, said once in a line: ten times at most for one request, two minutes
at most each. Every other answer is the service's refusal, `{"error", "hint"}` with its status (400, 401, 411,
413), said with both. The service keeps neither secret, only the SHA-256 of each one's text (its ASCII bytes,
never the bytes it decodes to; a bearer's is hashed the same way), and never the id: from the id alone it derives
the name it stores the share under and the key it seals each object with.
