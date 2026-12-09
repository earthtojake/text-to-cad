# Render types: the page's half of a document type

Binding for viewer work that touches more than one file format. The rule it exists to enforce:

> Shared viewer code never asks what a format **is**.

Every `renderFormat === RENDER_FORMAT.X` check, every pattern over a file's name and every rule that asks a
kind's name is a place a new format must be hand-added and a place an improvement to one format fails to reach
the others. What a format does lives in its renderer slice (`src/renderers/board`, `dxf`, `field`, `mesh`,
`robot`, `schematic` and `xbf`, one per view) and is described in [CAD renderer](cad-renderer.md#kit); what the
rest of the page needs to know of a document type, it reads from the type's view.

## A view's facts

The library's registry says what a document type is (`cad.registry`, generated into
`packages/core/src/lib/documentTypes.generated.js`: its id, its extensions, its view). The page's half of a type
is the view that draws it, which says a few facts with nothing loaded (`DocumentTypeFacts`, in
`file-viewer/types.ts`), in its slice's `view.js`:

| Fact | What it says | Who reads it |
|---|---|---|
| `id` | The renderer's id. | `selectRenderer`, the viewer's saved state. |
| `types` | The document types it draws, by their ids. | `defineFileRenderer`: its registration takes a file whose path or name ends in one of those types' extensions (`fileIsOf`, the registry's extensions). No renderer holds a pattern over a file's name. |
| `priority` | Which wins where two would take a file. | `selectRenderer`. |
| `features(scene)` | What its view offers of the Display modes and settings, for the scene it draws (`parts`, `explodeParts`). | Its own component; a snapshot reads the same rule by the view the registry gives the file's type (`viewFeaturesOf`, `@cad/core/common/viewSettings.js`). |
| `icon`, `icons` | What a list of files draws for a file of its types; `icons` where one type's differs. | The viewer, which reads them from its registrations (`typeIconsOf`) for every list of files under it (`TypeIconsContext`). |
| `picture` | `page` where its page draws the document's picture for the home itself. | Declared by the views whose own reader plots the file; the home's cards do not read it yet. |

A renderer's registration (`createXbfRenderer`, ...) is its view's facts with how it prepares and loads a file
(`DocumentTypeView`), and carries them: the registrations a viewer is given (`cadRenderers`) are the list of the
views.

| View | `types` | `features` | Icon |
|---|---|---|---|
| `xbf` | `xbf`, `step` | `documentViewFeatures`: every mode; no Parts or Explode of one part | `step` |
| `mesh` | `stl`, `threemf`, `glb` | `meshViewFeatures`: Solid, Parts of several, Clip, Explode where the scene's parts move apart | `stl-mesh`, `3mf-mesh`, `glb-mesh` |
| `dxf` | `dxf` | `flatViewFeatures`: nothing to cut | `dxf` |
| `robot` | `urdf`, `srdf` | `meshViewFeatures` | `robot` |
| `board` | `kicad_pcb` | `flatViewFeatures` | `kicad_pcb` |
| `schematic` | `kicad_sch` | `flatViewFeatures` | `kicad_pcb` |
| `field` | `gsl` | `fieldViewFeatures`: one look, and Clip | `field` |

## The icon

`file-viewer/navigation/entryIconKind.js` looks an entry's icon up by the type its format names
(`documentTypeId`: a kind, an alias of one, an extension's word such as `stp` or `gltf`) in the icons the
viewer's views say (`typeIconsOf(renderers)`, which the viewer puts up as `TypeIconsContext`: the generic viewer
imports no renderer), and `EntryIcon.jsx` draws the result: the spinner for a file still loading and lucide's plain `File` for every other kind, so the
kinds differ as data and a list of files draws one glyph. A format of no type gets `step`, and so does every
file of a list drawn outside a viewer.

An entry names its format twice, its document's `kind` and the resolved source format. When they
disagree, `entryIconKind` takes the first of `dxf`, `kicad_pcb`, `robot`, `field`, `stl-mesh`, `3mf-mesh`,
`glb-mesh` and `step` that either one names, and a file still loading is `loading` whatever its format.

A new type adds its id to a view's `types` (or a slice and a view of its own, its registration listed in
`cadRenderers`); no shared component learns its name.

## Enforcement

`tests/python/global/test_viewer_format_capability_policy.py` counts `RENDER_FORMAT.X` checks and
`isMeshRenderFormat` / `isRobotRenderFormat` calls in the non-test sources of every renderer slice: both
budgets are 0 and may not grow. It also asserts that those sources, the registry (`file-viewer/registry.ts`), the file list's icons (`file-viewer/navigation/entryIconKind.js`,
`icons.jsx`), the search of every document (`search/DocumentSearch.tsx`, `search/searchRows.ts`) and the file
source (`cad-viewer/catalog.ts`) contain neither; that every slice has a `view.js` saying its `types`,
`priority`, `features` and `icon`, which its registration reads; that no view or registration
holds a pattern over a file's name or a `matches` of its own; and that nothing asks a kind's name what its
view offers. `packages/ui/src/renderers/registrations.test.ts` holds the views to the registry: every type of
the generated table is one view's, each of its extensions opens in that view, and each view's `features` are
what a snapshot reads for the type's view. `scripts/test/check-kit-boundaries.mjs`
(`npm run check:boundaries`) holds the kit the same way: `renderers/kit` names no file format and
imports no file-family core module ([the rule and its check](cad-renderer.md#kit)).
