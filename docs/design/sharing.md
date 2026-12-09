# Sharing

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

`cad push` puts a file in the signed-in account on the remote (`https://cad.fun`, **The hosted service**), as the
next version of the account's document of its name, or a new document, and `--share` makes that document readable by
anyone with its link, in the hosted viewer and by `cad clone`, with no sign-in. A push is of one file, named by its
canonical path, and is its document's files: the file itself and the assets its viewing reads (**A share's files**),
which the hosted viewer reads as the viewer does, nothing made of them. A model is pushed by its `.xbf`, its document
(**Document lifetime**), and with it, unless `--no-source` says not to, its source: the files its build used, as its
build record names them, inside its project (**A model's source**). `cad clone` writes a document's files and its
source into a folder, a model's `.xbf` there at once with nothing run or built; the link then names that copy
wherever cad takes a document. `cad list --remote` lists the account's documents, and `cad delete LINK` deletes one
(**Listing and deleting**).

```bash
cad push arm.xbf                     # the next version of the account's arm/XBF/arm.xbf; only the account reads it
cad push arm.xbf --share --yes       # and anyone with its link; the first share on a computer: the person's yes, kept
cad push arm.xbf --no-source         # its .xbf alone, none of the code that made it
cad push bracket.step --name parts/bracket.step
cad list --remote                    # the account's documents, each with its link
cad clone https://cad.fun/p/<id> arm # its files and source written into ./arm, its file the library's; it runs nothing
cad delete https://cad.fun/p/<id>    # the account's document deleted, with its link; it asks first
```

FILE is turned into the file's canonical path (`ids.canonical`) before anything else: a path read from the folder
the command runs in. A document's link is no file of this computer's and is refused, naming `cad clone` (**A link is
on the remote**). A model's script is
refused in one line naming the `cad build SCRIPT.py::MODEL` that writes its `.xbf` (`wrong_type`, exit 2); so are a
folder, a file of no kind the remote keeps, and a robot description, a KiCad file or a GSL model, which stay on this
computer (`wrong_type`), each called by its type's noun (`a URDF`, `a KiCad board`). The remote keeps a model's
`.xbf`, a STEP, an STL, a 3MF, a GLB and a DXF: the hosted backend's row of the registry's one table of which backend
keeps which type (`cad.registry.KEPT`, `keeps`), which every list and every refusal here is read from.

Its name in the account is its path under its project (the folder its source is judged in for a model, **A model's
source**; the files' root for any other file, **A share's files**) after the project folder's own name
(`arm/XBF/arm.xbf`), or `--name` (of one FILE alone). A file this computer pushed before goes to the name it went to
then, and a file `cad clone` wrote of a document the account owns to that document's (**What is kept**). One name is
one document of the account's: a push to a name that is there is that document's next version, whichever computer
pushed the last, and a push to a name that is not makes a document, with a link of its own. A name the remote takes
no document by -- a hidden or empty segment, a `..`, a suffix not of its kind -- is refused (`invalid_argument`),
naming `--name`.

## What goes, where, for how long

- **What.** Its files (**A share's files**, below) and a model's source (**A model's source**), each by its path,
  its size and the SHA-256 of its bytes, and the document's kind. Its page reads those files as the viewer does: a
  model's or an `.xbf`'s `.xbf`, a STEP's file, an STL's, a GLB's or a 3MF's mesh, a DXF's drawing, each read in the
  page. Nothing is made of them on this computer, and its page never reads a model's source.
- **Where.** The account on the remote this computer is signed in to (`cad login`; `CAD_REMOTE_URL` names another
  remote, **The account**), as a version of the account's document: the same name pushed again is its next version,
  and only the files whose bytes the account does not hold travel. With no sign-in the command fails
  `signin_required` (exit 2, `next` `cad login`), before anything is uploaded: it never starts a sign-in itself,
  which only `cad login` does.
- **Who.** The account alone, signed in, by the document's link, `<origin>/p/<id>`. Shared, anyone with that same
  link: no account, no sign-in. They open its page, and `cad clone` writes its files and the source its last push
  sent.
- **Which version.** A document's link is the document's own, and sharing is a flag on the document: the link shows
  it as it is. So a later push of the file changes what anyone with the link sees, shared again or not, and a push
  with `--no-source` leaves the document with none. A push to a document that is shared already is therefore a
  share, held to the two rules below, `--share` given or not: the command reads the document this computer pushed
  the file as (or cloned as its owner) before anything goes.
- **For how long.** Until the person stops sharing it, on its page, or deletes it: on its page, or with `cad delete
  LINK`, which asks first. Deleting the document ends its link for everyone; the account deleted, every document
  of it.
- **Off.** The viewer's share setting keeps the person's no: every share is refused, `--yes` or not, until it is
  turned on again (`declined`, exit 1). A push that shares nothing -- no `--share`, to a document that is not shared
  -- is not sharing, and goes. `cad status` says which.

The first share on a computer is refused without `--yes`, in lines an agent passes on to the person (what goes --
for a model its `.xbf` and the source that made it, for a file document the file itself and the files it draws from,
which anyone with the link can open and download --, the folder the files go from and each one's path there, each
file left out, that which of its files go is judged by their names and kinds and never by what they hold (a source
file is read only to check its bytes against its build record), of a model that its source goes, for anyone with the
link to read, build and edit, what it is, the folder it goes from, each file's path there and each file of it left
out (`--no-source` pushes its files alone), or, where none goes, what its `.xbf` names of its code (**What a model's
.xbf says**), where, that each later push changes what the link shows, who can open it, for how long, how to end
it), naming the same command with `--yes` (`confirmation_required`, exit 2, with `next`), before anything is
uploaded. `--yes` keeps the agreement, and later shares need none: each push still lists its source, file by file,
before anything is uploaded (**A model's source**).

## A share's files

What a push holds among its files, and so a shared document, is one closed list by document kind, its type's own
(`cad._documents`: `Type.assets`, judged by `Type.asset`; gathered by `Type.closure`): the file itself and the
assets its own viewing reads, each by its suffix (a KiCad library table by its name). A file of any
other kind is left out of its files, and said (`Left out, not a design file of it`), whatever names it -- a project's
folder, a reference inside a file -- and the command refuses a push whose files would hold one before anything is
sent (`sharing.forbidden`). The only code a push holds is a model's source (**A model's source**), which its page
never reads.

**A model**, or any `.xbf`: the `.xbf`, at its path under its project (**A model's source**), or, of one pushed with
no source, at its own name, from its folder. Its push is the model as its last build made it, which a clone reads as
any `.xbf` with nothing run, and which the hosted viewer reads in the page. A model whose script or a module was
modified after it was last made -- the `.xbf`'s time, or, where a live worker of the running viewer service holds the
model and its last build is later, that build's (a build that takes the `.xbf` whole, its key the model's, writes
nothing) -- goes as that build made it, and of its source only the files as that build read them (each edited one is
left out, `changed`), in one line naming those files and the `cad build` of its script, which makes it again
(`--json`'s `edited`). Nothing is refused for it.

**A file document**: the file itself, at its own name.

**A robot description** and **a KiCad board or schematic** stay on this computer: `cad push` refuses each in one line
(`wrong_type`), and the remote keeps none. A read that lists one, which a clone may be given by whoever answers for a
remote, is judged by the rules that follow (**Cloning**).

**A GSL model** (`.gsl`) stays on this computer too: `cad push` refuses it in one line (`wrong_type`), and the remote
has no `gsl` kind. Its field and its checked mesh are omega-core's `gsl`, which the remote does not run; its mesh is
shared as a file of its own (`cad export part.gsl part.glb`, then `cad push part.glb`). Sharing one would need what
[hosted.md](hosted.md)'s **Not built yet** lists: omega-core in the read function's image, the field made as a derived
piece at a commit, and the files the model imports pushed as part of its closure, each named by the model's own key
(`cad.omega._mesh.made_of`) as a KiCad board's are by its project.

**A robot description** (a URDF, an SRDF): the file, its mesh files (each `<mesh filename>` of its visuals and
collisions, resolved as the viewer resolves one -- a path, `package://` -- of a mesh format the viewer knows), and an
SRDF's URDF with that one's, each at its path under the files' root, by a KiCad project's rule (below): the nearest
folder over the description that is a project the viewer has or a checkout's root, else the deepest folder that holds
them: a checkout or a project wherever it is (at a mount point, over one, a disk's root that is one) but never the home
folder or one over it; the deepest folder never a disk's root, a mount point nor a folder over one. So a ROS package goes as it is laid out (`urdf/arm.urdf`
and `meshes/`, under the checkout that holds it). A file outside the root is left out, and said. An SRDF that pairs with
no URDF has nothing to show.

**A KiCad board or schematic**: the file itself and the design files a clone needs to open it and work on it in
KiCad, each at its path under the files' root: the nearest folder over the file that is a project the viewer has (the
library's `projects`) or a checkout's root (it holds a `.git`), else the deepest folder that holds them, never the
person's home folder or a folder over it -- a checkout or a project may be at a mount point, over one, or a disk's root
--, while the deepest folder is never a disk's root, a mount point nor a folder over one (a file that no other folder holds is refused in one line, naming each way to push it that there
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
uploaded is those bytes, checked again as they are sent, or nothing (`<path> changed while it was pushed: push it
again`). The robot's page on the viewer service reads every file the viewer service reads of it (**Wire format**: **A
robot's files**): what a document's files hold is decided only as they are gathered.
A push's files are 4 GiB at most in all, what a clone writes, and 1,000 at most with its source's, what one commit
names.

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
said: build the model again to push it.

Left out, and said in the lines the push prints (`Of its source, left out, ...`):

- a path the record names outside the root, judged by its text alone and never touched (an absolute path, a drive, a
  UNC host, a way out of the root: an installed library, a file read from beside the project);
- a file gone, one reached through a link (a source file is never read through one), one that is no regular file (a
  pipe, a device: never waited on), and one of more than one name (a hard link, which may be a file outside);
- one changed since the build that made the model (`changed`, said with the `cad build` that makes it again) or of
  no bytes the record holds (`unrecorded`);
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

Each file of the source is listed, with its root, before anything is uploaded, on every push that sends any. The
commit names it apart from the document's files (`source`), so a page, which reads its document's files and never the
source, reads none of it. A source is code: no clone runs or builds it (**Cloning**). A push with `--no-source`
commits the document with none, and whoever reads it then reads none: a document holds what its last push sent.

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
   (the viewer service's `model_info`, for a live worker's last build), which it says. Then it holds the sign-in,
   and, of a push that shares (`--share`, or to a document it reads as shared already), the share setting and the
   agreement (**What goes, where, for how long**), before anything is uploaded.
2. The command asks which of the files' bytes the account lacks, uploads those and then commits the document, in its
   own process, as the signed-in account (`cad._account.client`), never through the viewer service or a worker, so
   an agent app's sandbox sees the connection and its network rules apply. Nothing is asked of the viewer service to
   make it, and two pushes of one name at once are two commits, which the remote orders (**The protocol**). The
   bytes go to the host the remote's signed links name, which is not the remote's own: a sandbox that limits hosts
   allows both. Proxies are taken from the environment, as `urllib` takes them. A connection that cannot be made, or
   an answer that is not the remote's (a proxy's refusal, with no JSON `error`), is said in one line: the network
   here does not reach the remote, and a sandbox that limits hosts must allow its host and the one its files are
   stored at. An answer of the remote's cut off part way (the connection closed or reset after its status came, or a
   body short of its length) is said as that, in one line: try again.
3. The agreement, the setting and each push in its file's entry of the library are written by the running viewer
   service for the command (`{"op": "share"}`), as every change of the library is, and as `cad update auto` has its
   switch written, since a sandboxed shell may not write the state folder; with none answering, the command writes
   them itself.

Its requests, and those of `cad clone`, `cad list --remote` and `cad delete LINK`, are ones a person asks for by
name (law 17): nothing else in cad reaches the remote, and nothing pushes again on its own: a build changes no
document of the account's until `cad push` runs again.

## Cloning

`cad clone LINK [FOLDER] [--json]`, `cad push`'s match: LINK a document's link (`<origin>/p/<id>`, its id a UUID);
a bare id, and any other path of an origin, is no link (`invalid_argument`). The command reads the document
(`GET /api/documents/<id>`) and then each file it lists (`GET /api/documents/<id>/file?name=<path>`), in its own
process, as `cad push` uploads. Where this computer is signed in to the link's origin it asks as the account, which
reads its own documents and any shared one; else as anyone, who reads a shared one. The account's token goes to the
origin it belongs to alone (`cad._account.client`): `CAD_TOKEN` to the configured remote, a sign-in to the origin it
was made with, either only over https or to this computer itself. A link of any other origin is cloned as anyone's,
with no token; and a file's route answers a redirect to a link that reads its bytes for a few minutes, at another
origin, which is followed without the token: that link is the credential there. A document no one may read by the
link -- deleted, its sharing stopped, another account's that is not shared, an id that names none -- is `not_found`,
naming `cad login` for its owner where no one is signed in; a token refused is `signin_required`.

Its files go into FOLDER, by default `./<the document's own file's name, less its suffix>`, as one tree, each at its
path in the document. A FOLDER that is there and holds anything is refused (`invalid_argument`), before anything is
asked. The read is judged before any file is asked for (`sharing.entries`), whoever answered it: each file must be a
path, a size and the SHA-256 of its bytes; every path is refused that would land outside the folder -- an absolute
path, a `..`, a drive, a backslash, a NUL or any other control or invisible character, a path twice (as any system
compares names: in any case, composed or not, with the dots and spaces Windows drops), a file where another's folder
is, more than 1,000 files, files it says are more than 4 GiB -- and so is the whole document where it would write a
version control's file (as `cad push` leaves out, and a repository's bare form at any depth), and a FOLDER in a
version control's folder or that would make its own one (`sharing.unsafe_folder`): a later command there, `git
status`, a shell prompt's, would run what their settings name; nothing the clone itself does runs or builds what it
writes. A clone writes only what a push of its kind holds: the document is the first file its read lists, whose kind
is its kind, and the whole clone is refused, naming the first file that is neither an asset of that kind
(`sharing.asset`) nor, of a model's source, a name a source may hold (`sharing.source_name`, the rule `cad push`
chooses by: a hidden file or folder, an agent's or an editor's settings, an agent's instructions file, a file Python
or a loader runs without reading it as text, a file Python runs at start-up, a name Windows cannot hold): `the
link's files cannot be cloned: it holds .claude/settings.json, which is no file of a model (a document holds its file
and that file's assets, and a model's source, which is what its build record names, byte for byte, never a hidden
file, settings, instructions, or a file Python or a loader runs unread or at start-up), so cad pushed no such file;
nothing was written`. A document of no kind this release clones (a later release's) is refused the same way, naming
`cad update` and the browser its link opens in.

Every file is written into a folder made beside FOLDER, kept only as the bytes its read names (their size, their
SHA-256: `plate.xbf did not arrive as the bytes its read names`), four at a time, and moved in once all are whole,
never over a file put in FOLDER meanwhile, so a refused or broken clone leaves nothing. A model's source is held to
the build record its `.xbf` holds there, before any file is moved in (`sharing.checked_source`): each must be a file
the record names, at that path, of the bytes the record holds for it, or the whole clone is refused, naming it (`it
holds lib/extra.py, which the build record of the document it is the source of does not name`, `..., whose bytes
are not the ones the build record ... holds for it`), and nothing is written; so what a clone writes of a source is
what that record says made the document, and no other file. A document deleted or pushed again between its read and
its files: `<link> changed or was deleted while it was cloned ...; nothing was written: clone it again`
(`not_found`). A link to a file's bytes whose time ran out is the store's refusal, said with its status.

It says what it wrote and the file the link is of, every local file by its absolute path. Of a model with its
source, it says `Its source matches the build record /home/me/clones/arm/XBF/arm.xbf holds: every file it names,
byte for byte`, or, where the document holds not all the record names, which, each where it would be here (`not in
the document`: a file left out where it was pushed, such as one edited since; `outside it`: a path outside the
folder, judged by its text and never read); and then, as plainly, that the source is the code of whoever pushed it,
that any command run in that folder runs it -- a test runner, an install from its dependency files, and the printed
`cad build`, which first installs what the script's header and the project's `pyproject.toml`, `uv.lock`, `uv.toml`
or requirements name, from wherever they point (a package index, a URL; a packaged project built by its own build
backend), before the model's code runs --, that its matching the record proves only that its files are the ones a
record, also written by whoever pushed it, names, so its code and those files are to read before running anything
there, and that a package folder or a module named like one of Python's own runs ahead of the one its name says. Of
a model with no source, it says that the `.xbf` is the model as its last build made it, to open, inspect, measure
and export, with nothing to build or run. It runs nothing and builds nothing, and makes no project: the next steps
it prints are `cad viewer` of the file's absolute path, which shows it as it was pushed, and, of a model with its
source, the `cad build SCRIPT::MODEL` that builds it again (its script by its absolute path, its model the function
the record names), for the person to run once they have read its code. Building again is theirs to ask for, never
the clone's.

**An earlier `.xbf`.** A document pushed by an earlier release holds the `.xbf` that release wrote. A clone writes
it byte for byte and reads none of it but its build record; what opens it is this release's reader, as it opens any
`.xbf` (**Wire format**): one of a format this release still reads opens, inspects and exports as it is, and one it
no longer reads is refused by the verb that opens it, naming the build that writes it again. A build record of an
earlier schema, which holds no bytes to check a file by, names no source a clone can hold to it: a document that
lists a source beside such an `.xbf` is refused (`whose bytes are not the ones the build record ... holds for it`),
and one with none clones as its `.xbf` alone. The command it prints is `cad build`, whichever release pushed it.

The file the link is of goes into the library with the link it came from and whether the signed-in account owns it
(**What is kept**) -- its read says where it is in the account (`location`) to its owner alone --, written by the
running viewer service as a push is, so that it is among the viewer's Recents and, of one the account owns, a push
of it commits that document's next version. Any other clone pushed goes to a name of its own. Where the library cannot keep it, a line says so. A clone
is a clone on the computer that pushed the document too: its files are written, into a folder of its own.

`--json` is one object: `link`, `owned` (and, where it is, `location`, its name in the account, and `shared`),
`version`, `folder`, `name`, `files` (`count`, `bytes`, `paths`: every file it wrote), `file` (the document's own),
`source` (null, or `count`, `paths`, `script` and `function`, `differs`, each `path` -- where it would be here --
and `why` -- `missing`, `outside` --, `build`, and `warning`, the words on running it) and `next`; `folder` and
every path it gives are absolute.

## Listing and deleting

`cad list --remote [PLACE] [-q WORDS] [--json]` reads the signed-in account's home on the remote (`GET /api/home`)
and prints it as `cad list` prints this computer's: PLACE is `recents` (by default), `starred` or `projects`; each
row its star, name, kind, when it changed, its link (at the origin the command asked, the one `cad clone` and `cad
delete` take), its name in the account and `shared` where anyone with the link reads it. `--json` is the remote's
read, each row's `path` that link. A folder of this computer's is no place of an account's home (`not_found`); no
sign-in is `signin_required`.

`cad delete LINK [--yes] [--json]` deletes the account's document the link names (`DELETE /api/documents/<id>`),
with its link, for anyone it was shared with too. It cannot be undone, so the command reads the document first, says
its name, its link and whether it is shared, and asks, as every command that destroys asks (**Consent**): at a
terminal the question; elsewhere (an agent, a pipe, `--json`) nothing happens without `--yes`
(`confirmation_required`, exit 2, naming the same command with `--yes`). A link that names no document of the
account's -- none, or another account's shared one, which is its owner's to delete -- is `not_found`. No file of
this computer's is touched. What this computer kept of a push as that document goes with it: the `remote` record of
its id is dropped from each entry of the library that holds one (the entry itself stays, with its star), and the
files are said (`--json`: `forgot`), so a push of such a file then makes a new document, by the file's own name.
`cad delete PATH` is the other half and never reaches the remote: it forgets this computer's record of the push, the
document stays, and, since one name is one document, a later push of the file under the same name is that
document's next version; the line it prints says so, with the `cad delete LINK` that deletes it.

Nothing in the commands stops sharing a document while keeping it: that is its page's.

## A link is on the remote

A path is on this computer; a document's link -- `<origin>/p/<id>`, of the remote `CAD_REMOTE_URL` names or of
`https://cad.fun` (`sharing.document_link`) -- is on the remote. A link never stands for a file of this computer's,
on the computer that pushed the document or cloned it either: what a command does with one follows from where the
document is (cli.md's **Work on the remote**).

- **`cad inspect`, `cad snapshot`, `cad export`, `cad dfm`** run on the remote, on the document as the account holds
  it now, as the signed-in account, and answer here; a Quick Edit packet's `input` (and a job's) that is a link is
  drawn there too. A selector after the link, `<link>#<selector>`, is the ref it is in the document: `cad inspect
  'https://cad.fun/p/<id>#head_shell/f:...'`.
- **`cad viewer LINK`** is the document's page on the remote, opened in the browser.
- **`cad clone LINK`** writes its files here, and **`cad delete LINK`** deletes the account's document.
- **`cad fea`, `cad push`**, a snapshot's `OUT.png` and an export's `DST` work on files of this computer's, and
  refuse a link in one line: ``<link> is a document on cad.fun, not a file of this computer's: ... `cad clone
  <link>` writes its files here`` (`wrong_type`, exit 2, with `next`). The CAD app's `cad_open` and `cad_show`
  refuse one the same way.

A link of another origin is no document's name. A link to a page of this computer's own viewer (the one `cad viewer`
prints) is not a document's link: it is the file that page shows.

## What is kept

The settings' `share` section: `{"agreed": "<ISO time>"}`, and `"on": false` once turned off.

The library (`library.json` in the state folder, `cad._state.library`), which this user alone may read or write
(0600 on POSIX), and which the viewer service alone writes, as it writes every change of the library (a command asks
it to, and writes it itself only where none answers). A pushed file is in it, its entry found by the file's
canonical path, and its entry's `remote` holds, by each remote's origin, its document there: its id, which its link
is made of, its name in the account and the version this computer pushed last:

```json
{"path": "/home/me/arm/XBF/arm.xbf", "created": 1764000000.0, "opened": 1764000100.0,
 "remote": {"https://cad.fun": {"id": "<document id>", "name": "arm/XBF/arm.xbf", "version": "<version>"}}}
```

The next push of the file goes to that `name`. Whether the document is shared is the account's to say, each time,
never kept. A file a clone wrote is in it too: the file of the clone's the link is of, its entry's `origin` the link
it came from and whether the signed-in account owns it, with, of one it owns, its document's id and its name there,
which a push of it commits to again; one entry holds a link: the latest clone of it.

```json
{"path": "/home/me/arm/XBF/arm.xbf", "created": 1764000000.0,
 "origin": {"link": "https://cad.fun/p/<document id>", "owned": true, "id": "<document id>", "name": "arm/XBF/arm.xbf"}}
```

A build of 0.12 before this protocol kept another record of a push (a 22-character id, a counted `revision`, the
`share` made of it): it reads still, its `name` is the name the file's next push goes to, and its ids name no
document of the remote's now, so no link names the file until it is pushed again, which writes this record in its
place.

The library holds no secret of a push: the account's tokens are the keychain's (**The account**). What a command
says of a push is worked out from there and from the remote's answer. Nothing else is kept: the account says which
bytes it holds, each time. The command is counted as any command is, nothing of the push.

## What it prints

Of a push that sends a source, first, before anything is uploaded: its source's root and each file's path there
(`Its source, from /home/me/arm: arm.py, lib/sizes.py, pyproject.toml`) and a line for each kind of its files left
out (on standard error, each line after the command's name, under `--json`). Then a line of what travelled: `Pushed
arm.xbf to cad.fun as arm/XBF/arm.xbf (a new document): <what>; <travelled>.` -- whether the push made the document
(`a new document`), changed it (`its next version`) or found it as it was (`unchanged`); what goes (`its .xbf, which
the hosted viewer reads as the viewer does`, `the file itself`, and `its source (3 files)`); and the files and bytes
uploaded this time (`3 files, 4.0 MiB uploaded`, or `nothing uploaded, the account holds every file of it`); then
the folder its files go from and each file's path there (`Its files, from /home/me/arm: XBF/arm.xbf`), a line for
each kind of file left out (`Left out, outside the project: ...`, `Left out, no longer on the disk: ...`, `Left out,
a version control's file ...`, `Left out, not a design file of it: ...`, `Left out, a link to a file that is not a
design file of it inside the project ...`, `Left out, not a file but a pipe, a device or a socket ...`); of a model
none of whose source goes, why (`Its source does not go: ...`) or what of it was left out (`Of its source, left out,
outside the project: ...`, `Of its source, left out, changed since the build that made the model ...`, with the `cad
build` that makes the model again from them); and the line of its code changed since its last build. Last, `Link:
<origin>/p/<id>   (shared: anyone with the link opens and downloads it)`, or `(only you, signed in)`.

`--json` is one object, `{"ok": true, "remote", "files": [...]}`, a row a file: `path`, `name`, `id`, `version`,
`link`, `made` (whether this push made the document), `changed` (whether it changed it), `shared` (whether anyone
with the link reads it), `sent` (`what`, and this time's `files` and `bytes`), `files` (its files: `count`, `bytes`,
`file` -- the pushed file's path among them --, `root`, the folder they go from, `paths`, each one's there),
`left_out` (each `path` and `reason` -- `outside`, `gone`, `name`, a name no push takes, `control`, a version
control's file, `kind`, of no kind a push of it holds, `link`, with `to`, its file's path under the root or null for
one outside it, or `special`, a pipe, a device or a socket), `source` (null where none goes; else `count`, `bytes`,
`root`, the folder it goes from, `script`, its path there, `paths`, `left_out`, as the files', with `ignored`, what
the project's own rules skip, `nested`, inside another repository, `linked`, a file of more than one name,
`changed`, other bytes than the record's, `unrecorded`, none recorded, and `withheld`, why none of it goes, or
null), `edited` (a model's code modified since its last build, each by its path here) and `kept` (whether the
library kept the push).

## The protocol, as the command speaks it

The account's routes (**The hosted service**), each under `<remote>/api` with the account's bearer token
(`cad._account.client.request`: refreshed where it must be, a `401` refreshed once more), JSON in and out. A request
that changes something carries `x-cad-viewer: 1`, as the service's pages send it. Every request that carries the
token, a clone's read of a file too, is made by one opener (`client.opened`): refused before it is sent unless its
origin is https or this computer itself (`localhost`, `127.0.0.0/8`, `[::1]`), and a redirect to another origin
followed without it. The remote is `https://cad.fun`; `CAD_REMOTE_URL`, an http or https origin, names another (a
test's, a staging remote), and so does `cad login URL`, which keeps it as the `remote` setting (**The account**).

**The files.** The file itself and its assets (**A share's files**), by their paths under the files' root:
relative, `/` separated, with no empty, `.` or `..` segment, at most 1024 bytes. **The source**, a model's (**A
model's source**), by its paths under the same root, by the same rule. 1,000 files at most in all.

**`POST /api/uploads`** `{"files": [{"sha256", "size", "name"?}, ...]}`, each file's bytes once, 1,000 at a time:
`{"uploads": [{"sha256", "url", "method": "PUT", "headers"}, ...], "held": [<sha256>, ...], "expires"}` -- a signed
link for each the account lacks, and those it holds already, which do not travel.

**`PUT <url>`**, four at a time: the file's bytes as the body, with the headers the link was signed with and no
`Authorization` -- the link is the credential, at the store's origin, which is not the remote's. `200`; `412` where
the account came to hold the bytes meanwhile, which is as good; `403` for a link whose time ran out, on which the
links of the files not yet sent are asked for again, once. The store's refusals are XML, said with their status and
code.

**`POST /api/documents`**, the commit, by name: `{"name": <its name in the account>, "kind", "files": [{"name",
"sha256", "size"}, ...], "source"?: [...], "shared"?: true}` -- the document's own file first among `files`, which
its page reads first, then the others by their paths; `shared` only with `--share` (absent, sharing stays as the
account has it). `201` (a new document) or `200` (its next version, or the same again), its owner's read: `{"id",
"kind", "name", "version", "files": [{"name", "size", "version"}, ...], "source"?, "location", "shared", "link"}`. A
`409` whose `code` is `missing`, naming `missing` digests (bytes the account holds no more): they are uploaded
again, then the commit made again, once. A `409` whose `code` is `conflict` (another commit of the document won
meanwhile): committed again, once, over it. A `400` says what is wrong with the commit. The command says whether the
push made the document from what it read before (a document of that name it pushed as, there still), not from the
status alone.

**`GET /api/documents/<id>`**, a clone's and a delete's read, and a push's of the document it pushed before: the
read above to its owner; to anyone else, and to no one signed in, the same less `location`, `shared` and `link`,
where the document is shared; `404` otherwise, `401` to no one.

**`GET /api/documents/<id>/file?name=<path>`**, a clone's, a file at a time: `307` to a link that reads the file's
bytes for a few minutes, followed without the token.

**`DELETE /api/documents/<id>`**, `cad delete LINK`'s. **`GET /api/home?place=&q=`**, `cad list --remote`'s: the
home's read, as the viewer's own `/api/home` answers one.

A `429` is waited out for its `Retry-After`, said once in a line: ten times at most for one request, two minutes
at most each. Every other answer is the remote's refusal, `{"error", "hint"}` with its status, said with both.
