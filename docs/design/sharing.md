# Sharing

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

`cad push` puts a file in the signed-in account on the remote (`https://cad.fun`, **The hosted service**), as the
next revision of the account's file of its name, and `--share` gives it a link anyone can open in the hosted viewer,
and download from, with no sign-in. A push is of one file, named by its canonical path, and is its document's files:
the file itself and the assets its viewing reads (**A share's files**), which the hosted viewer reads as the viewer
does, nothing made of them. A model is pushed by its `.xbf`, its document (**Document lifetime**), and with it, unless
`--no-source` says not to, its source: the files its build used, as its build record names them, inside its project
(**A model's source**). `cad run --share SCRIPT.py` pushes and shares each `.xbf` its run's models made, once the run
exits 0. `cad clone` writes a link's files and its source into a folder, a model's `.xbf` there at once with nothing
run or built; the link then names that copy wherever cad takes a document.

```bash
cad push arm.xbf                     # the next revision of the account's arm/XBF/arm.xbf; only the account reads it
cad push arm.xbf --share --yes       # and its link; the first share on a computer: the person's yes, kept
cad push arm.xbf --share --no-source # its .xbf alone, none of the code that made it
cad push bracket.step --name parts/bracket.step
cad run --share arm.py               # the run, then each .xbf it made pushed and shared, a line each with its link
cad clone https://cad.fun/p/<id> arm # its files and source written into ./arm, its file the library's; it runs nothing
cad clone https://cad.fun/p/<id>     # of a document of the signed-in account's: a push of it commits to it again
```

FILE is turned into the file's canonical path (`ids.canonical`) before anything else: a path read from the folder
the command runs in, a link this computer's copy of it (**A link names this
computer's copy**). A model's script is refused in one line that names `cad run --share SCRIPT.py`, which runs it and
pushes the `.xbf` it writes (`wrong_type`, exit 2); so are a folder, a file of no kind the remote keeps, and a robot
description or a KiCad file, which stay on this computer (`wrong_type`). The remote keeps a model's `.xbf`, a STEP, an
STL, a 3MF, a GLB and a DXF (`sharing.KINDS`).

Its name in the account is its path under its project (the folder its source is judged in for a model, **A model's
source**; the files' root for any other file, **A share's files**) after the project folder's own name
(`arm/XBF/arm.xbf`), or `--name` (of one FILE alone). A file this computer pushed before goes to the name it went to
then, and a file `cad clone` wrote of a document the account owns to that document's (**What is kept**), so a push
of either is that file's next revision; any other push of the same name is one too. A name the remote takes no file
by -- a hidden or empty segment, a `..`, a suffix not of its kind -- is refused (`invalid_argument`), naming `--name`.

## What goes, where, for how long

- **What.** Its files (**A share's files**, below), a model's source (**A model's source**), and in the revision's
  manifest a pointer at the document among them (`sharing.document`: its kind, its name and its own file). Its page
  reads those files as the viewer does: a model's or an `.xbf`'s `.xbf`, a STEP's file, an STL's, a GLB's or a 3MF's
  mesh, a DXF's drawing, each read in the page. Nothing is made of them on this computer, and its page never reads a
  model's source.
- **Where.** The account on the remote this computer is signed in to (`cad login`; `CAD_REMOTE_URL` names another
  remote, **The account**), as a revision of the account's file: the same name pushed again is its next revision, and
  only what changed travels. With no sign-in the command fails `signin_required` (exit 2, `next` `cad login`), before
  anything is uploaded: it never starts a sign-in itself, which only `cad login` does.
- **Who.** The account alone, signed in (its private link, `<origin>/p/<id>`). With `--share`, anyone with the
  share's link, `<origin>/p/<id>` too (another id): no account, no sign-in. They download its files and its source (unless
  `--no-source`) from the files' link, `<share link>.zip`, and a model's, an `.xbf`'s or a STEP's file from its
  page's exports too, which write the file as it is.
- **Which revision.** A share pins one revision of one file, a file at most one share. A later push changes nothing
  anyone with the link sees until it is shared again (`--share`), which moves the share to the revision just pushed;
  `--no-source` then serves that revision without its source.
- **For how long.** Until the share or the file is deleted (on the account's page, `<origin>/account`, which lists
  both, or `DELETE /v1/shares/<id>`, `DELETE /v1/files/<name>` with a credential that carries `cad:build`), or the
  account. Deleting the file deletes every revision and share of it at once.
- **Off.** The viewer's share setting keeps the person's no: every `--share` is refused, `--yes` or not, until it is
  turned on again (`declined`, exit 1). A push without `--share` is not sharing, and goes. `cad status` says which.

The first share on a computer is refused without `--yes`, in lines an agent passes on to the person (what goes --
for a model its `.xbf` and the source that made it, for a file document the file itself and the files it draws from,
which anyone with the link can open and download --, the folder the files go from and each one's path there, each
file left out, that which of its files go is judged by their names and kinds and never by what they hold (a source
file is read only to check its bytes against its build record), of a model that its source goes, for anyone with the
link to read, build and edit, what it is, the folder it goes from, each file's path there and each file of it left
out (`--no-source` pushes its files alone), or, where none goes, what its `.xbf` names of its code (**What a model's
.xbf says**), where, who can open it, for how long, how to delete it), naming the same command with `--yes`
(`confirmation_required`, exit 2, with `next`), before anything is uploaded. `--yes` keeps the agreement, and later
shares need none: each push still lists its source, file by file, before anything is uploaded (**A model's source**).
`cad run --share` asks the same before the script runs, naming itself with `--yes`.

## A share's files

What a push holds among its files, and so a share of it, is one closed list by document kind (`sharing.ASSETS`): the
file itself and the assets its own viewing reads, each by its suffix (a KiCad library table by its name). A file of any
other kind is left out of its files, and said (`Left out, not a design file of it`), whatever names it -- a project's
folder, a reference inside a file -- and the command refuses a push whose files would hold one before anything is
sent (`sharing.forbidden`). The only code a push holds is a model's source (**A model's source**), which its page
never reads.

**A model**, or any `.xbf`: the `.xbf`, at its path under its project (**A model's source**), or, of one shared with
no source, at its own name, from its folder. Its push is the model as its last run made it, which a clone reads as
any `.xbf` with nothing run, and which the hosted viewer reads in the page; its pack is any size: a file larger than a
pack goes on into the next (**The packs**). A model whose script or a module was modified after it was last made --
the `.xbf`'s time, or, where a live worker of the running viewer service holds the model and its last run is later, that run's
(a run that takes the `.xbf` whole, its key the model's, writes nothing) -- goes as that run made it, and of its source
only the files as that run read them (each edited one is left out, `changed`), in one line naming those files and `cad
run` of its script, which makes it again (`--json`'s `edited`). Nothing is refused for it.

**A file document**: the file itself, at its own name.

**A robot description** and **a KiCad board or schematic** stay on this computer: `cad push` refuses each in one line
(`wrong_type`). An earlier share service's link to one, which `cad clone` still writes, holds its files by the rules
the earlier release shared them by, which follow, and a clone of it is judged by them (**Cloning**).

**A robot description** (a URDF, an SRDF): the file, its mesh files (each `<mesh filename>` of its visuals and
collisions, resolved as the viewer resolves one -- a path, `package://` -- of a mesh format the viewer knows), and an
SRDF's URDF with that one's, each at its path under the files' root, by a KiCad project's rule (below): the nearest
folder over the description that is a project the viewer has or a checkout's root, else the deepest folder that holds
them: a checkout or a project wherever it is (at a mount point, over one, a disk's root that is one) but never the home
folder or one over it; the deepest folder never a disk's root, a mount point nor a folder over one. So a ROS package goes as it is laid out (`urdf/arm.urdf`
and `meshes/`, under the checkout that holds it). A file outside the root is left out, and said. An SRDF that pairs with
no URDF was not shared: it has nothing to show.

**A KiCad board or schematic**: the file itself and the design files a clone needs to open it and work on it in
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
(`sharing.controlled`): cloned, it would make a later command in that folder, `git status` among them, run what its
settings name. The `HEAD` of a repository's bare form is no asset of any kind.

**What is judged is the file that would be read.** A file joins a push by its path in it (the path its document
names it by, under the files' root) and by the file that path reaches, every segment resolved -- a link, a Windows
junction, a folder reached through one: both must be inside the root and on the list (`sharing.asset`, which also
takes no path with a hidden segment, one that begins with a `.`). So a link goes, at its own path and with the bytes
of the file it points to, only where that file is a design file of the document inside the project (a footprint
library linked in from a folder of the project, a package's mesh folder that is a link into its workspace's sources);
any other is left out and said, `Left out, a link to a file that is not a design file of it inside the project (a
share takes a link only to one): <path> (to <its file's path in the project>)`, or `(to outside the project)`, which
names nothing outside it. A library folder that is a link out of the project is that one line, none of its files
listed. The file the person names is judged by the file it reaches too: `<FILE> is a link to a file that is no STEP:
push the file it names, by its own name` (`wrong_type`). Each file is opened once, never through a link at its last
segment and never waiting on a pipe or reading a device (`Left out, not a file but a pipe, a device or a socket,
which no share reads`), checked to be the file its path reached when it was judged, and read for its SHA-256; what is
uploaded is those bytes, checked again as they are packed, or nothing (`<path> changed while it was pushed: push it
again`). A robot's page reads its files themselves, so a mesh its files leave out -- outside the project, named by a
path that leaves it, a link out of it or to a file of another kind, a pipe -- is said once in the files' line and in
the share's manifest (`leftOut`), and its page refuses the robot as it refuses one whose mesh is missing, naming the
mesh and why it was left out. The robot's page on the viewer service reads
every file the viewer service reads of it (**Wire format**: **A robot's files**): what a share holds is decided only as it is
shared.
A push's files are 4 GiB at most in all, what a clone writes.

What the list promises, and what not: it is a rule of names and kinds, never of contents. No file goes among a
push's files whose name is of no listed kind -- no `.py`, script, notebook, settings, instructions or key -- however a
project or a link names it; a file whose name is of a listed kind goes whatever its bytes are (a `tool.py.step` is a
STEP to it), and a clone writes it as that kind's file, which nothing cad does runs. A hard link is a file like any
other: it cannot be told from the file it shares its bytes with.

## A model's source

A model's push holds, beside its `.xbf`, the source that made it, unless `cad push --no-source` says not to: exactly
what its build used, as the build record its `.xbf` holds names it (**Build closure**; `previous.recipe`) -- its
script, each module of the project it imported, each file its build read (a font a text used is no file of it), and the
dependency files of its project (`pyproject.toml`, `uv.lock`, `uv.toml`, `requirements.txt` in the nearest folder over
its script that holds a `pyproject.toml` or a `.git`) --, each file whose bytes, read once, are the ones the record
holds for it, at its path under the project's root (`sharing.source_files`). So a push's source is what made its
document, and a record from elsewhere -- an `.xbf` someone sent, naming a file of the person's beside it -- can send no
file whose bytes its maker did not already know. The root is found from the `.xbf` and its script, never from the
other paths the record names, and from the script only where it is there with the bytes the record holds for it, so a
record cannot widen it with a script it names and does not hold (`sharing.source_root`): the nearest folder over both
that is a project the viewer has or a checkout's root, wherever it is (at a mount point, over one, a disk's root that is
one) but the home folder or one over it; else the deepest that holds both, never a disk's root, a mount point nor a
folder over one.
Where the script is not there as recorded, or only such a folder holds it with the `.xbf`, the root is the `.xbf`'s own
project (a checkout's root or a project over it, else its folder), and the script is left out as `gone`, `changed` or
`outside`. The `.xbf` goes at its path under the root too, so the push is one tree, as the project lays it out. Only a model has a source:
the viewer service knows what made a document only by an `.xbf`'s build record. A STEP, a mesh or a DXF a model declared names
no model, and an `.xbf` whose record names no script (a shape handed over, a file another program wrote) none: each
is pushed as its files. A record of an earlier release, which holds no bytes to check a file by, sends no source,
said: run the model again to push it.

Left out, and said in the lines the push prints (`Of its source, left out, ...`):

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
- a name no clone writes (`sharing.source_name`): a hidden segment (a `.env`, an editor's settings), a file Python
  runs at start-up (`sitecustomize.py`, `usercustomize.py`), an agent's instructions file (`sharing.UNSAFE_SOURCE`), a
  name Windows cannot hold (`aux.py`, a trailing dot or space), a version control's file or a repository's bare form,
  each name compared by one recipe the service and the page follow too (`sharing.name_key`: its compatibility form,
  `İ` and `ı` as `i`, ASCII letters in any case);
- two files one where a system compares names without their case (`parts.py` and `Parts.py`, `①.py` and `1.py`:
  `collides`), both, by the key the clone, the service and the page use too (`sharing.collision_key`: each segment's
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

Each file of the source is listed, with its root, before anything is uploaded, on every push that sends any. It goes
in packs of its own, after the files', so a page, which fetches its document's own file first and never the source,
reads none of it. A source is code: no clone runs or builds it (**Cloning**). A share made with `--no-source` serves
its revision without its source; pushed and shared again, it moves to the new revision, and the revision it pinned
goes within a day once nothing pins it. Deleting the file removes every revision and share of it at once.

**What a model's .xbf says.** The push carries the file's own bytes, and the `.xbf` holds its build closure as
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
   is no document cad wrote (from its header and its last bytes: no kernel reads it); of a model, it reads the build
   record its `.xbf` holds for its source (**A model's source**) and for the code modified since the model was made
   (the viewer service's `model_info`, for a live worker's last run), which it says. Then it holds the sign-in, the
   share setting and the agreement (**What goes, where, for how long**), before anything is uploaded.
2. The command packs the files the account lacks, uploads those packs and then commits the file's manifest in its own
   process, as the signed-in account (`cad._account.client`), never through the viewer service or a worker, so an agent app's
   sandbox sees the connection and its network rules apply; with `--share`, it then makes the share or moves it.
   Nothing is asked of the viewer service to make it, and two pushes of one file at once are two commits, which the
   remote orders (**The protocol**). Proxies are taken from the environment, as `urllib` takes them. A connection
   that cannot be made, or an answer that is not the remote's (a proxy's refusal, with no JSON `error`), is said in one
   line: the network here does not reach the remote, and a sandbox that limits hosts must allow its host. An answer of
   the remote's cut off part way (the connection closed or reset after its status came, or a body short of its length)
   is said as that, in one line: try again.
3. The agreement, the setting, each push in its file's entry of the library and where its files are in the file's
   folder of the cache are written by the running viewer service for the command (`{"op": "share"}`), as every change of the
   library is, and as `cad update auto` has its switch written, since a sandboxed shell may write neither the state
   folder nor the cache; with none answering, the command writes them itself.

`cad run --share` runs the script as `cad run` does, with `CAD_RUN_MODELS` naming a file each model the run builds
appends its `.xbf` to; once the run exits 0 it pushes and shares each, as `cad push FILE --share` does, in one line
each (`Shared /work/arm/XBF/arm.xbf as arm/XBF/arm.xbf (revision 3): <link>   (anyone with the link)`). A run that exits otherwise shares nothing
and says so, its exit status the command's; one that made no model says that. `--share` takes a script: `-c`, `-m`,
`-` and a command are refused (`usage`, exit 2), as are `--no-source` and `--yes` without it.

Its requests, and `cad clone`'s, are ones a person asks for by name (law 17): nothing else in cad reaches the remote,
and nothing pushes again on its own: a build changes no file of the account's until `cad push` or `cad run --share`
runs again.

## Cloning

`cad clone LINK [FOLDER] [--json]`, `cad push`'s match: LINK a page's link (`<origin>/p/<id>`: a share's, or a
document's of the signed-in account's) or a share's files' link (`<origin>/p/<id>.zip`), or an earlier share
service's link (`<origin>/<id>`, `<origin>/<id>.zip`) while that share lives; a bare id is no link. A page's link does
not say which it is: where the account is signed in to its origin, one request (`GET /v1/documents/<id>/manifest`)
says whether the id is a document of its own, which a share's link never needed asking before; a sign-in refused
there is said, naming `cad login`, never cloned as a share in its place. The command downloads the link's zip in its
own process, as `cad push` uploads -- a share's `<origin>/p/<id>.zip` and an earlier link's `<origin>/<id>.zip`,
public, and a document's `<origin>/v1/documents/<id>/zip` with the account's token (a page's link no share has, to
an account not signed in, is `not_found`, naming `cad login` for its owner) -- and writes its files and its source into FOLDER, by default `./<name>`, the folder the zip holds, as
one tree, each at its path in the share. The account's token goes to the origin it belongs to alone
(`cad._account.client`): `CAD_TOKEN` to the configured remote, a sign-in to the origin it was made with, either only
over https or to this computer itself. A page's link of any other origin is cloned as anyone's share, with no token
and nothing asked of it but its zip; a redirect to another origin is followed without the token. A FOLDER that is there and holds
anything is refused (`invalid_argument`), before anything is downloaded. Every entry is refused that would land
outside it -- an absolute path, a `..`, a drive, a backslash, a NUL or any other control or invisible character, a
link, anything but a file or a folder, a path twice (as any system compares names: in any case, composed or not, with
the dots and spaces Windows drops), an entry outside the zip's one folder, files the zip says are more than 4 GiB --
and so is the whole zip where it would write a version control's file (as `cad push` leaves out, the zip's one folder
named `.git` too, and a repository's bare form at any depth, whoever served it), and a FOLDER in a version control's
folder or that would make its own one (`sharing.unsafe_folder`): a later command there, `git status`, a shell
prompt's, would run what their settings name; nothing the clone itself does runs or builds what it writes. A clone
writes only what a push of its kind holds: the zip names
the file the share is of (its `Cad-Share-Document` header, the manifest's `document`'s `file`), whose kind is its
kind, and the whole zip is refused, naming its first entry that is neither an asset of that kind (`sharing.asset`) nor,
of a model, a name its source may hold (`sharing.source_name`, the rule `cad push` chooses by: a hidden file or
folder, an agent's or an editor's settings, an agent's instructions file, a file Python or a loader runs without
reading it as text, a file Python runs at start-up, a name Windows cannot hold): `the link's files cannot be cloned:
it holds x/.claude/settings.json, which is no file of a model's share (a share holds its file and that file's assets,
and a model's source, which is what its build record names, byte for byte, never a hidden file, settings,
instructions, or a file Python or a loader runs unread or at start-up), so cad pushed no such file; nothing was
written`. A model's source is then held to the build record its
`.xbf` holds, where the files are written aside, before any is moved in (`sharing.checked_source`): each must be a file
the record names, at that path, of the bytes the record holds for it, or the whole clone is refused, naming it (`it
holds x/lib/extra.py, which the build record of the document it is the source of does not name`, `..., whose bytes are
not the ones the build record ... holds for it`), and nothing is written; so what a clone writes of a source is what
that record says made the document, and no other file. A share whose document is of no kind this release shares (a later release's), or a zip that
names none, is refused the same way, naming `cad update` and the browser its link opens in. Every file is written into a
folder made beside FOLDER, checked against its CRC-32 and the size the zip says, and moved in once all are whole,
never over a file put in FOLDER meanwhile, so a refused or broken zip leaves nothing. The zip, which the remote makes
from the revision's manifest's files (an earlier share's from its sealed manifest), is what a clone judges. A share
the remote holds no more: "This shared model has expired or was deleted." (`not_found`); a document's link the
account does not hold: `<link> is no document of this account's.` (`not_found`); a document's link refused the
account's token: `signin_required`.

It says what it wrote and the file the link is of, the one its zip names, every local file by its absolute path. Of
a model with its source, it says `Its source matches the build record /home/me/clones/arm/XBF/arm.xbf holds: every
file it names, byte for byte`, or, where the link holds not all the record names, which, each where it would be here
(`not in the link`: a file left out where it was pushed, such as one edited since; `outside it`: a path outside the
folder, judged by its text and never read); and then, as plainly, that the source is the code
of whoever pushed it, that any command run in that folder runs it -- a test runner, an install from its dependency
files, and the printed `cad run`, which first installs what the script's header and the project's `pyproject.toml`,
`uv.lock`, `uv.toml` or requirements name, from wherever they point (a package index, a URL; a packaged project built
by its own build backend), before the model's code runs --, that its matching the record proves only that its files
are the ones a record, also written by whoever pushed it, names, so its code and those files are to read before
running anything there, and that a package folder or a module named like one of Python's own runs ahead of the one
its name says. Of a model with no source, it says that the `.xbf` is the model as its last run made it, to
open, inspect, measure and export, with nothing to build or run. It runs nothing and builds nothing, and makes no
project: the next steps it prints are `cad viewer` of the file's absolute path, which shows it as it was pushed, and,
of a model with its source, `cad run` of the script's, which builds it again, for the person to run once they have
read its code. Building again is theirs to ask for, never the clone's. The file the link is of goes into the library with the link
it came from and whether the signed-in account owns it (**What is kept**) -- a document's link always; a share's where
the account's shares (`GET /v1/shares`) list it, with its document's name there --, written by the running viewer service as
a push is, so that it is among the viewer's Recents, the link names it on this computer (**A link names this
computer's copy**), and, of one the account owns, a push of it commits that document's next revision; it says so
(`It is your own document, arm/XBF/arm.xbf: a push of /home/me/clones/arm/XBF/arm.xbf commits its next revision`).
Any other clone pushed makes a file of its own. Where the library cannot keep it, a line says so. `--json` is one object: `local` (false),
`link`, `owned`, `folder`, `name`, `files` (`count`, `bytes`, `paths`: every file it
wrote), `file` (the shared file), `source` (null, or `count`, `paths`, `script` and `function`, `differs`, each `path`
-- where it would be here -- and `why` -- `missing`, `outside` --, `run`, and `warning`, the words on running it) and
`next`; `folder` and every path it gives are absolute.

**A share this computer pushed.** A share's link this computer's library holds (**What is kept**: that remote's
origin and that share's id), whose file is still where it was pushed from, is downloaded by no one: the command writes
nothing, FOLDER included (said where one is given), and says where its file is, which is where to work on it:
`https://cad.fun/p/<id> was pushed from this computer: it is /home/me/arm/XBF/arm.xbf. Nothing was downloaded; work
there.` `--json`: `local` (true), `link`, `file`, `ignored` (the FOLDER given, or null) and `next` (`cad viewer <file>`: the file is this
computer's own). A share of another remote, one deleted, or one whose file moved or went is no such share: its link
is downloaded as any other.

## A link names this computer's copy

Wherever cad takes a document -- the source of every verb (`cad snapshot`, `cad inspect`, `cad export`, a
check), a Quick Edit packet's `input` (and a job's), a ref's FILE, `cad viewer`'s FILEs and `cad push`'s -- a link of
the remote `CAD_REMOTE_URL` names or of `https://cad.fun` (a page's `<origin>/p/<id>`, a share's or a document's, or an
earlier share's `<origin>/<id>`) names this computer's copy of what it is of, so that a shared page's prompt
reads here as a local page's does:

- **a file this computer pushed**: the file pushed as the document of that id, or shared under it, by its entry's
  `remote` in the library;
- **else a clone of it**: the file of the clone's the link is of, by its entry's `origin`, whose file is there; a
  model's `.xbf` is there with nothing run;
- **else**, of an earlier share's link, the file an earlier release shared under it or imported from it (an entry's
  `shares` or `imported`);
- **else** -- none, or one whose file is gone -- it is refused in one line, ``<link> is a shared model this computer
  has no copy of: run `cad clone <link>`.`` (`not_found`, exit 2, with `next`).

A selector after the link, `<link>#<selector>`, is the same in the copy as in the share: `cad inspect
'https://cad.fun/p/<id>#head_shell/f:...'`. A link of another origin, or a files' link (`.zip`), is no document's
name. Nothing of it goes through the viewer service's knowledge of a model: the library's entries are this computer's
own.

## What is kept

The settings' `share` section: `{"agreed": "<ISO time>"}`, and `"on": false` once turned off.

The library (`library.json` in the state folder, `cad._state.library`), which this user alone may read or write
(0600 on POSIX), and which the viewer service alone writes, as it writes every change of the library (a command asks
it to, and writes it itself only where none answers). A pushed file is in it, its entry found by the file's canonical
path, and its entry's `remote` holds, by each remote's origin, its file there: the document's id, the file's name and
the revision last pushed, and, once shared, its share's id and link:

```json
{"path": "/home/me/arm/XBF/arm.xbf", "created": 1764000000.0, "opened": 1764000100.0,
 "remote": {"https://cad.fun": {"id": "<document id>", "name": "arm/XBF/arm.xbf", "revision": 3,
                                "share": {"id": "<share id>", "link": "https://cad.fun/p/<share id>"}}}}
```

The next push of the file goes to that `name`, and a share made again keeps its `share` until another is answered.
A file a clone wrote is in it too: the file of the clone's the link is of (its zip's `Cad-Share-Document`), its
entry's `origin` the link it came from and whether the signed-in account owns it, with, of one it owns, its document's
id and its file's name there, which a push of it commits to again; one entry holds a link: the latest clone of it.

```json
{"path": "/home/me/arm/XBF/arm.xbf", "created": 1764000000.0,
 "origin": {"link": "https://cad.fun/p/<document id>", "owned": true, "id": "<document id>", "name": "arm/XBF/arm.xbf"}}
```

An earlier release's `shares` (each share service's view link, its two keys and its expiry) and `imported` (the share's
view link an import came from) are read as they are, and kept: such a link still names its file here, and an entry
whose file is gone stays while such a share lives, until its expiry. The library holds no secret of a push: the account's tokens are the keychain's
(**The account**). What a command says of a push is worked out from there and from the remote's answer. The command
is counted as any command is, nothing of the push.

In the pushed file's own folder of cad's cache, `documents/<id>/` (**The store**), beside what the cache keeps of the
file, `stored.json`: where each file of its last push lives, by the SHA-256 of its bytes, `{"origin": "<the remote>",
"files": {"<sha256>": [["<pack id>", <offset>, <length>], ...]}}`. One of another remote, or one that cannot be read,
is none: every file is packed again (and only the packs the account lacks travel). Nothing there is needed: deleted,
the next push packs every file again, and the account keeps each pack once.

## What it prints

Of a push that sends a source, first, before anything is uploaded: its source's root and each file's path there
(`Its source, from /home/me/arm: arm.py, lib/sizes.py, pyproject.toml`) and a line for each kind of its files left out
(on standard error, each line after the command's name, under `--json`). Then a line of what travelled: `Pushed
arm.xbf to cad.fun as arm/XBF/arm.xbf (revision 3): <what>; <travelled>.` -- what goes (`its .xbf, which the hosted
viewer reads as the viewer does`, `the file itself`, and `its source (3 files)`), and the files and bytes uploaded
this time (`3 files, 4.0 MiB uploaded`; pushed again, `2 files changed, 67.4 KiB uploaded`, or `nothing changed,
nothing uploaded`); then the folder
its files go from and each file's path there, as its zip holds them (`Its files, from /home/me/arm: XBF/arm.xbf`), a
line for each kind of file left out (`Left out, outside the project: ...`, `Left out, no longer on the disk: ...`,
`Left out, a version control's file ...`, `Left out, not a design file of it: ...`, `Left out, a link to a file that
is not a design file of it inside the project ...`, `Left out, not a file but a pipe, a device or a socket ...`); of
a model none of whose source goes, why (`Its source does not go: ...`) or what of it was left out (`Of its source,
left out, outside the project: ...`, `Of its source, left out, changed since the run that made the model ...; `cad run
.../arm.py` makes the model again from them`); and the line of its code changed since its last run. Shared, `Shared:
<origin>/p/<id>   (anyone with the link)      Files: <origin>/p/<id>.zip`; and last `Your copy: <origin>/p/<id>   (only
you, signed in)`.

`--json` is one object, `{"ok": true, "remote", "files": [...]}`, a row a file: `path`, `name`, `id`, `revision`,
`link` (the account's own, `/p/<id>`), `made` (whether this push made the file), `share` (null, or `link` and `zip`),
`sent` (`what`, this time's `files`, `bytes` and `packs`, `format`), `files` (its files: `count`, `bytes`, `file` --
the pushed file's path among them --, `root`, the folder they go from, `paths`, each one's there), `left_out` (each
`path` and `reason` -- `outside`, `gone`, `name`, a name no push takes, `control`, a version control's file, `kind`,
of no kind a push of it holds, `link`, with `to`, its file's path under the root or null for one outside it, or
`special`, a pipe, a device or a socket), `source` (null where none goes; else `count`, `bytes`, `root`, the folder
it goes from, `script`, its path there, `paths`, `left_out`, as the files', with `ignored`, what the project's own
rules skip, `nested`, inside another repository, `linked`, a file of more than one name, `changed`, other bytes than
the record's, `unrecorded`, none recorded, and `withheld`, why none of it goes, or null), `edited` (a model's code
modified since its last run, each by its path here) and `kept` (whether the library kept the push).

## The protocol, as the command speaks it

The account's routes (**The hosted service**), each under `<remote>/v1` with the account's bearer token
(`cad._account.client.request`: refreshed where it must be, a `401` refreshed once more), JSON in and out but a
pack's bytes. Every request that carries the token, a clone's download too, is made by one opener
(`client.opened`): refused before it is sent unless its origin is https or this computer itself (`localhost`,
`127.0.0.0/8`, `[::1]`), and a redirect to another origin followed without it. The remote is `https://cad.fun`; `CAD_REMOTE_URL`, an http or https origin, names another (a test's
stand-in, a staging remote). `CAD_SHARE_URL`, its earlier name, is read for one more minor release, said once on
standard error when it is.

**The files.** The file itself and its assets (**A share's files**), by their paths under the files' root:
relative, `/` separated, with no empty, `.` or `..` segment, at most 1024 bytes; 200,000 files at most, with the
source's. **The source**, a model's (**A model's source**), by its paths under the same root, by the same rule; no path
is among both.

**The packs.** Each file whose bytes `stored.json` does not place in a pack the account still holds, as one gzip
member (RFC 1952: level 6, mtime 0, no file name), back to back in packs: the document's own file first, which its page
reads first, then the others by their paths; then, in packs of their own, the source's files by their paths, so no
pack holds both a file and source a page would have to fetch with it. Files of the same bytes are one member, named
twice. A pack is closed at 4 MiB, and a member that does not fit the room left goes on into the next, so a file of any
size (a large `.xbf`) is the ranges of as many packs as it needs. A pack's id is the lowercase hex SHA-256 of its
bytes.

**`POST /v1/packs/missing`** `{"packs": [<pack id>, ...]}`, 10,000 at a time: `{"missing": [...]}`, those the
account holds no copy of -- of the packs `stored.json` places (packed again where gone) and of the new ones.

**`PUT /v1/packs/<pack id>`**, 4 at a time, only those missing: `Content-Type: application/octet-stream`,
`Content-Length`, the pack as the body. `201` `{"pack", "bytes"}`; a pack too large is `413`, one whose bytes are not
its id's `400`.

**`PUT /v1/files/<name>`**, the commit (the name percent-encoded but its `/`): the revision's manifest, format
`cad-file/1`: its `name` (a model's `.xbf`'s stem, else the file's name, 1 to 200 characters, no control character,
the name its zip's folder takes), its `document` (`sharing.document`: its `kind`, the type's id; its `name`, its
file's; its `file`, its path among the files), its `files`, each by its path with its bytes' SHA-256 and size and
`at`, the ranges of packs whose bytes, joined in order, are its member, and, of a model with its source, `source`, its
files the same way:

```json
{"format": "cad-file/1", "name": "arm",
 "document": {"kind": "xbf", "name": "arm.xbf", "file": "XBF/arm.xbf"},
 "files": {"XBF/arm.xbf": {"sha256": "<64 hex>", "bytes": 5242880, "at": [["<pack id>", 0, 4194304],
                                                                        ["<next pack id>", 0, 1052094]]}},
 "source": {"arm.py": {"sha256": "<64 hex>", "bytes": 2210, "at": [["<source pack id>", 0, 912]]},
            "pyproject.toml": {"sha256": "<64 hex>", "bytes": 310, "at": [["<source pack id>", 912, 241]]}}}
```

`201` (a new file) or `200` (its next revision), the file's entry (`{"id", "name", "kind", "bytes", "revision",
"created", "updated", "link", "share", "made_by"}`). A `409 missing_packs` naming `missing` packs (the sweep took one
meanwhile): the files in them are packed and uploaded again, then the commit made again, once. A `409 conflict`
(another commit of the file won meanwhile): committed again, once, over it. A `400 bad_request` says what is wrong
with the manifest.

**`POST /v1/shares`** `{"source": <the document's id>, "with_source": <not --no-source>}`, with `--share`: `201`
made or `200` moved to the current revision, `{"id", "link": "<origin>/p/<id>", "zip": "<origin>/p/<id>.zip",
"document", "revision"}`.

**`GET /v1/documents/<id>/manifest`**, a clone's, signed in: one request, whether the account owns the link's
document (`200`, the file's name there in `Cad-File-Name`) or not (`404`); of none, **`GET /v1/shares`**, whether
it owns the link's share, and its document's id and name. A refusal of the first, or no answer, is the clone's.

**The zips**, a clone's: `GET /p/<id>.zip` (a share's, public), `GET /v1/documents/<id>/zip` (a document's, its
owner's bearer) and `GET /<id>.zip` (an earlier share's, public): its files and its source, as a zip of one folder
named for the manifest's `name`, each at its path in it, with `Cad-Share-Document`, the path of the file it is of
among them (percent-encoded UTF-8). `404` for a share or a document the remote holds no more, or never did.

A `429` is waited out for its `Retry-After`, said once in a line: ten times at most for one request, two minutes
at most each. Every other answer is the remote's refusal, `{"error", "hint"}` with its status, said with both.
