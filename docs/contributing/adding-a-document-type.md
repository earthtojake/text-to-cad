# Adding a document type

A **document type** is a file cad shows: one lowercase underscore id, the same in Python, the CLI, the
registry, the server, the viewer and the JavaScript, with a view (`document`, `mesh`, `drawing`,
`robot`, `plot`, `field`), a place in the viewer and, where cad draws it, a snapshot. The words and the laws are
[the laws](../design/laws.md) (**Definitions** and laws 22 to 29);
how the registry, a type's object and its commands work is the design page
[Document types and integrations](../design/document-types-and-integrations.md).

A file cad only writes or checks is no document type, however much cad does with it: give its tool's
integration an operation instead
([Adding an integration](adding-an-integration.md#start-from-the-tool), the second question). A type
usually arrives with the tool that makes or checks it, an integration with that guide of its own; the
[walkthrough](#walkthrough-a-type-and-its-integration-together-kicad) below adds both at once. This
guide records what the types so far needed, and is no template for the next.

## Checklist

- [ ] **The id.** Lowercase, a valid Python name, the tool's own word for the format where it has one
      (`kicad_pcb`, not `pcb`; `threemf`, because `3mf` is no Python name). It never changes.
- [ ] **The registry entry**, a `DocumentTypeEntry` in `_TYPES` (`packages/cad/src/cad/registry.py`):
      the id, its title, a one-line summary, its extensions (the first the one a written file takes),
      its MIME type, its view, the content it carries, its operations (each from the closed set,
      `cad.registry.OPERATIONS`, with the integration it needs), whether it has a reader (and the
      integration that reader needs, `reader_integration`), and whether its files are made by a
      producer (`decorator`) or changed in place by an edit (`Edit`: `<type>.edit`, a `with` block),
      never both (law 29). `wire` only if a released protocol already spells it otherwise; a new type
      never needs one. Its `noun` (a file of it in a line's words: `a STEP`) and its `implementation`, the
      name of the class below. `python -m cad.registry <id>` prints the entry's help.
- [ ] **Its implementation**: a class of `cad._documents.Type` (`packages/cad/src/cad/_documents/`), the
      one interface of what cad does of a type's files, whose every method has the answer of a type that
      is one file nothing is made of: write only what the type does otherwise (the files a page reads
      beside its own, `files`; who draws its picture, `pictured` and `picture`; what a page downloads it
      as, `exports`; what a share of it holds beside its own file, `assets` and `closure`; the function,
      the runner and the parser of an operation that is not its family's, `operation`, `runner` and
      `parser`, and a verb's form that is its own, `usage`; this computer's apps that open its file,
      `apps`), in an existing
      family's class where it behaves as that family does, else
      in a module of its own, imported by the package's `__init__`.
      `tests/python/packages/cad/test_document_type_table.py` holds a row of what every type does: add
      the type's.
- [ ] **Which backend keeps it**: a computer's own viewer keeps every type; add the type's id to the
      `hosted` row of `cad.registry.KEPT` only once the hosted service draws it. Every list of what a
      remote takes, and every refusal of what it does not, is read from that row.
- [ ] **Regenerate what is made from the code**: `scripts/generated/regenerate.py` writes the JavaScript
      table of the types (`packages/core/src/lib/documentTypes.generated.js`) and the documentation site's
      copy of the registry and its references again (`--check` names what is stale).
      `tests/python/packages/cad/test_registry.py` fails until you do.
- [ ] **The type's package**, `packages/cad/src/cad/<id>/__init__.py`, ending in `_bind(__name__)`
      (`cad._internal.document_type.bind`), with the id added to `cad._TYPES`
      (`packages/cad/src/cad/__init__.py`). Put here only what takes paths, plain values or our own
      types (the signature rule, law 24): its reader, its check (`validate`, ...), its
      standard's own vocabulary. It imports no third-party library; a helper that takes a tool's
      objects is that integration's. `tests/python/packages/cad/test_core_imports.py` holds
      both.
- [ ] **Its operations.** Every operation it lists must run through the verb that runs it, a command
      (`cad export FILE ...`, `cad inspect FILE`: `cad.registry.VERBS`) and never a function of the
      library's: the verbs read the type from the file's suffix and run what it does (`operation_for`,
      its function found by `cad._internal.verbs.operation`), so a new type needs no command of its own. `export`, `snapshot` and `inspect`
      of a file cad reads are the engine's verbs; a check is the type's own function, named for
      what it checks (`validate`, which `cad inspect` runs of a robot description; a 3D type's `dfm` is
      the one manufacturing check every 3D type shares), answering `cad.results.CheckResult` (findings
      with a severity, a code and a location). A tool's own check of its files (KiCad's `drc` and
      `erc`) is its integration's operation instead (`cad kicad drc`). A type whose every operation is one
      tool's work (a GSL model's, omega's `gsl`) has them as its own functions (`cad.gsl._check`: its
      `validate`, `export` and `snapshot`), each run in the command's process where that holds the
      integration, else in its environment (the type's `operation` and `runner` name them). A new operation name
      is a change to the closed set; a new verb must be code-free, frequently needed and meaningful across
      types (law 26).
- [ ] **Its command line.** Each kind of runner is made in `cad/_cli/document_types.py`, and the type's
      `runner` and `parser` say which is each operation's (`OPERATIONS` reads them): a check's options
      are generated from its function's signature, the default, and one that needs a parser of its own
      gets one there, named by the type. Pin the verbs' commands of the type in
      `tests/python/packages/cad/cli/test_cli_commands.py`.
- [ ] **The viewer.** A renderer for its view in `packages/ui/src/renderers/` (or an existing one's
      registration), listed in `cadRenderers` (`packages/ui/src/cad-viewer/renderers.ts`) and
      designed as [Designing its viewer](#designing-its-viewer) says. The page's half of the type is its
      view's facts (`renderers/<view>/view.js`, which its registration carries): the type's id in the
      view's `types`, which takes its files by the registry's extensions, what its view offers
      (`features`) and its icon in a list of files (`icon`).
- [ ] **The receiver.** A new kind crosses the analytics wire: add it to `apps/api/src/events.mjs`
      in a new schema version; `tests/python/global/test_telemetry_vocabulary_sync.py` holds the two
      together.
- [ ] **Tests**: the reader and the checks on fixtures the test builds, the command's refusals, a
      renderer unit ([Testing](testing.md#adding-a-test)). A test in a suite's folder runs with that
      suite; a kind of path no rule in `scripts/github-workflows/select_checks.py` names runs every
      job until it has one ([CI](testing.md#ci)).
- [ ] **Docs to touch**: the laws' **Definitions** (the list of ids) and their shape of the
      package, the design pages' **CLI**, the viewer service's page's **Commands**, the skill that teaches
      the type, the README and the docs site's homepage (`apps/docs/src/lib/content.ts`) if they list
      formats, and `AGENTS.md` only if a repo-level rule changed.

## Designing its viewer

The rules are the shared UI's documents. Read, in this order:

- [`design-system.md`](../../packages/ui/docs/design-system.md), binding for every control: the tokens
  (`tokens.css`) and the two scales (a desktop's `text-ui` 13/20, the panel's `text-xs` 12/16; a phone's each step 2px
  up), the components (the toolbar button, `ValueDropdown`, the panel's rows, `SettingsCard`, `PanelActions`), the
  floating surface, and touch.
- [`viewer-ux.md`](../../packages/ui/docs/viewer-ux.md), binding for the layout: what goes where and why
  (`FloatingToolBar`, `SubToolbar`, `ToolPopover`, `FlatPanel` (the view's panel), `ToolStack`, `ToolPanel`, the
  display column), what each file shows, and the patterns.
- [`cad-renderer.md`](../../packages/ui/docs/cad-renderer.md): the renderer kit -- shell, inspector,
  viewport, tools, camera, view settings.
- [`renderers.md`](../../packages/ui/docs/renderers.md) and
  [`file-viewer.md`](../../packages/ui/docs/file-viewer.md): `defineFileRenderer` and registration.
- [`render-types.md`](../../packages/ui/docs/render-types.md): shared viewer code never asks what a
  format is.
- [`viewer-host.md`](../../packages/ui/docs/viewer-host.md): environmental effects come from the host.
- [`annotation.md`](../../packages/ui/docs/annotation.md),
  [`view-updates.md`](../../packages/ui/docs/view-updates.md),
  [`render-mode.md`](../../packages/ui/docs/render-mode.md) and
  [`loading.md`](../../packages/ui/docs/loading.md).

The steps:

1. **Pick the nearest existing view kind and compose it from the kit; never write a bespoke shell.**
   A 3D mesh view (the model renderer, `renderers/xbf`, and the `mesh` and `robot` ones), a flat drawing (`dxf`), a flat plot
   (`kicad_pcb`, on the kit's `FlatViewFrame` and `useFlatView`), or a field marched with no mesh (`gsl`,
   `renderers/field`, from the shader its route answers: `GET /api/documents/<id>/field`).
2. **Support every standard tool that applies to the type**: Select (its picks are the type's refs,
   shown as chips), Draw and Measure. Supply the type's display controls in the corner and its panel tabs (a
   tree, layers).
3. **Keep parity with `cad snapshot`** where it draws the type: it draws the same view in software
   (not a KiCad board's or schematic's, whose still is KiCad's own plot, `cad run kicad-cli pcb export png`; nor a
   GSL model's, whose still is of its checked mesh, not the field its page marches).
4. **Say every string in all six locales** (`scripts/test/check-ui-strings.mjs` holds it).
5. **Respect the kit's boundaries** (`scripts/test/check-kit-boundaries.mjs`) and the design system's
   checks.
6. **Test at the cheapest level**: jsdom and unit tests first; one browser spec, through the shared
   harness, only for what needs WebGL; and the renderer in
   `packages/ui/src/renderers/registrations.test.ts`.

The worked example is the KiCad board view (`packages/ui/src/renderers/board/`): a flat view like a
drawing's, on `FlatViewFrame`, with Select, Draw and Measure, its Parts, Nets and Layers tabs, the shared
display column (Side, 2D/3D, Style and Projection in 3D) and Preview's shared Settings card, and
its refs as chips.

## Walkthrough: a type and its integration together (KiCad)

KiCad's boards came as one change: the `kicad_pcb` document type and the `kicad` integration, which
runs KiCad's own command, `kicad-cli`. Where each item of the two checklists landed:

1. **Is KiCad an integration?** Yes, kind C
   ([Is it really an integration?](adding-an-integration.md#is-it-really-an-integration)): our code
   runs `kicad-cli` for design-rule checks and fabrication exports. Reading a `.kicad_pcb` file is
   not KiCad's code but ours, for a file format: that is the document type's, not the integration's.
2. **The integration's entry** (`INTEGRATIONS["kicad"]`): process kind `separate`, the probe for
   `kicad-cli` with the minimum version our exports need and the install hint said when it is
   missing, and `commands`, so `cad run kicad-cli ...` runs it. Its extra, `cad[kicad]`, is kicode,
   pinned exactly: KiCad's headless `kicad-cli` and its IPC API client, KiPy, one nightly's build of
   both (GPL-3.0-or-later as KiCad is, run as a program and imported as KiPy's MIT client). The
   person's own KiCad is never run; the `cad` command installs the extra's environment the first time
   a board command needs it.
3. **The type's entry** (`DOCUMENT_TYPES["kicad_pcb"]`): `.kicad_pcb`, viewed as a `plot`, its content
   (the board's layers, footprints and pads, nets, tracks, vias and zones, its outline), and its
   operation: `export`, the `kicad` integration's, and KiCad's `drc` the integration's own. Its still and its
   summary were our own code's too, until 0.12: KiCad's own plot and summary give them (`cad run kicad-cli pcb export
   png`, `pcb export stats`), KiPy reads the board inside its edit, and `cad snapshot` and `cad inspect` of a board
   say so in one line.
   It has no decorator: a board is no model's output but a file changed in place, so its entry names
   its edit (`Edit("kicad", ...)`).
4. **The type's package**, `cad/kicad_pcb/`: `export` and `edit` hand the board to the `kicad` integration
   (`cad.kicad._export`, `_session`), imported when they run, so the type's package still imports no third-party
   library. It held `read(path)` and `inside(...)` too until 0.12, which took paths and our own board objects, so
   they were the type's (the signature rule); a script reads a board through KiPy inside its edit now, and the
   names say so in one line (`REMOVED`). Our reader of the file format is the viewer's page's alone
   (`@cad/core`'s `lib/kicad`); cad reads none in Python.
5. **The commands**: `cad kicad drc BOARD`, `cad export BOARD DST [--as
   gerbers|drill|pos|bom|step|glb|odb|ipc2581|pdf|dxf]` (DST a file by its suffix, a folder or a
   `.zip`: `cad/kicad/_destination.py`), with a parser of its own in `_cli/document_types.py`.
6. **The external program and the edit**: `cad/kicad/_program.py` finds and runs `kicad-cli` through
   the library's one helper (`cad/_internal/programs.py`), and `cad/kicad/_session.py` is the edit;
   each module's docstring is its mechanism. Every rule that keeps a desktop app out holds and is
   tested: only `kicad-cli` (`kicad-cli.exe`) is ever run, kicode's (or the one
   `CAD_KICAD_CLI` names) and never one on `PATH` or in KiCad's installation folders, no `DISPLAY` or
   `WAYLAND_DISPLAY` reaches it, and the server never starts KiCad by itself: Open in hands a
   `.kicad_*` file to a person's own KiCad at their click (`cad/_viewer/open_in.py`). What is
   made from an edited board is the command, run on the file after the block:

   ```python
   from cad import kicad_pcb

   with kicad_pcb.edit("board.kicad_pcb") as b:   # KiPy's open Board (kicode's); the file is the source
       ...
   ```

   ```bash
   cad export board.kicad_pcb STEP/board.step
   ```
7. **The viewer**: the board renderer (`packages/ui/src/renderers/board/`), the plot payload the page's
   KiCad reader makes (`packages/core/src/lib/kicad/`) from the project's files the server lists in the document's
   read and sends by name (`cad/_viewer/kicad_project.py`, through `document_files.py`: `GET
   /api/documents/<id>` and its `file?name=`), and its icon.
8. **Tests and CI**: board fixtures written by the tests, the commands' refusals, the reader's goldens
   (`scripts/generated/kicad-goldens.mjs`), the edit's lifecycle with the server
   and KiPy stood in for, and a CI job (`kicad`, `scripts/test/test-kicad.sh`) that makes the
   environment of `cad[kicad]` as cad does and runs the real round trip and every export in
   it, its cost stated in the pull request.
