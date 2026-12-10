# Support matrix

<!-- GENERATED from `cad._service.support` (`as_markdown`): do not edit. `scripts/generated/regenerate.py` writes it,
and `tests/python/packages/cad/test_support.py` fails when this page and the function differ. -->

What cad does, of which document type, asked where and answered by what. One function decides every cell,
`supported(surface, backend, document_type, operation)` in `cad._service.support`, from four things the code says
once each:

1. the **document type** implements the operation (`cad._documents`);
2. the **backend** has the feature the operation needs there (its feature members, which `GET /api/server` names);
3. the backend keeps documents of the type (`cad.registry.KEPT`);
4. the **surface** offers the operation on that backend (`cad._service.support.OPERATIONS`).

A **surface** is where something is asked: the CLI, the MCP tools, the CAD app (the page in an agent app's thread)
and the viewer (the page in a browser). A **backend** is what answers: a computer's own (`local`) or the hosted
service (`hosted`). Where a cell is no, its note is the sentence a person is refused with.

## Document types by backend

| Document type | Files | `local` | `hosted` |
|---|---|---|---|
| XBF | `.xbf` | yes | yes |
| STEP | `.step`, `.stp` | yes | yes |
| STL | `.stl` | yes | yes |
| GLB | `.glb` | yes | yes |
| 3MF | `.3mf` | yes | yes |
| DXF | `.dxf` | yes | yes |
| URDF | `.urdf` | yes | no [1] |
| SRDF | `.srdf` | yes | no [2] |
| KiCad PCB | `.kicad_pcb` | yes | no [3] |
| KiCad schematic | `.kicad_sch` | yes | no [4] |
| GSL | `.gsl` | yes | no [5] |

## Operations by surface and backend

An operation of a document is of the types the next table gives it. What it needs is the feature a backend is refused without, by the key `GET /api/server`'s `features` names it by. A dash: the surface has none of it there, and no way to ask.

| Operation | What it is | Needs | CLI, `local` | CLI, `hosted` | MCP tools, `local` | MCP tools, `hosted` | CAD app, `local` | CAD app, `hosted` | viewer, `local` | viewer, `hosted` |
|---|---|---|---|---|---|---|---|---|---|---|
| `view` | a document shown in the page | nothing | yes | yes | yes | yes | yes | yes | yes | yes |
| `cad build` | a model's script run, and its document made | `tasks` on `hosted` | yes | yes | yes | yes | - | - | - | - |
| `cad inspect` | a document's facts and checks | `tasks` on `hosted` | yes | yes | yes | yes | - | - | - | - |
| `cad snapshot` | a document's pictures | `tasks` on `hosted` | yes | yes | yes | yes | - | - | - | - |
| `cad export` | a document written as another kind of file | `tasks` on `hosted` | yes | yes | yes | yes | - | - | - | - |
| `cad dfm` | a part checked for a way of making it | `tasks` on `hosted` | yes | yes | yes | yes | - | - | - | - |
| `cad fea` | a stress study solved | nothing | yes | no [6] | - | - | - | - | - | - |
| `cad list` | the documents a backend holds, listed | `account` on `hosted` | yes | yes | yes | yes | yes | yes | yes | yes |
| `cad delete` | a document deleted | nothing | yes | yes | yes | yes | yes | yes | yes | yes |
| `cad push` | a computer's file put in an account | `account` on `hosted` | - | yes | - | yes | - | - | - | - |
| `cad clone` | an account's document written to a computer | `account` on `hosted` | - | yes | - | yes | - | - | - | - |
| `save as` | a document saved as another kind of file, from the page | nothing | - | - | - | - | yes | yes | yes | yes |
| `preview` | a model shown at other values of its parameters | `previews` | - | - | - | - | yes | no [7] | yes | no [7] |
| `open in` | a document's file opened in another app | `openIn` | - | - | - | - | yes | no [8] | yes | no [8] |

## Operations by document type and backend

Each cell is the backends an operation is done on of a document of the type, by a surface that has it there. A dash: the type has none of it.

| Document type | `view` | `cad inspect` | `cad snapshot` | `cad export` | `cad dfm` | `cad fea` | `cad push` | `cad clone` | `save as` | `preview` | `open in` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XBF | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | `local`, `hosted`: no [6] | `hosted` | `hosted` | `local`, `hosted` | `local`, `hosted`: no [7] | - |
| STEP | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | `local`, `hosted`: no [6] | `hosted` | `hosted` | `local`, `hosted` | - | `local`, `hosted`: no [8] |
| STL | `local`, `hosted` | - | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | - | `hosted` | `hosted` | `local`, `hosted` | - | `local`, `hosted`: no [8] |
| GLB | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | - | `hosted` | `hosted` | `local`, `hosted` | - | `local`, `hosted`: no [8] |
| 3MF | `local`, `hosted` | - | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | - | `hosted` | `hosted` | `local`, `hosted` | - | `local`, `hosted`: no [8] |
| DXF | `local`, `hosted` | `local`, `hosted` | `local`, `hosted` | - | `local`, `hosted` | - | `hosted` | `hosted` | - | - | - |
| URDF | `local`, `hosted`: no [1] | `local`, `hosted`: no [1] | `local`, `hosted`: no [1] | - | - | - | `hosted`: no [1] | `hosted`: no [1] | - | - | - |
| SRDF | `local`, `hosted`: no [2] | `local`, `hosted`: no [2] | `local`, `hosted`: no [2] | - | - | - | `hosted`: no [2] | `hosted`: no [2] | - | - | - |
| KiCad PCB | `local`, `hosted`: no [3] | - | - | `local`, `hosted`: no [3] | - | - | `hosted`: no [3] | `hosted`: no [3] | - | - | `local`, `hosted`: no [3] |
| KiCad schematic | `local`, `hosted`: no [4] | - | - | `local`, `hosted`: no [4] | - | - | `hosted`: no [4] | `hosted`: no [4] | - | - | `local`, `hosted`: no [4] |
| GSL | `local`, `hosted`: no [5] | `local`, `hosted`: no [5] | `local`, `hosted`: no [5] | `local`, `hosted`: no [5] | - | - | `hosted`: no [5] | `hosted`: no [5] | - | - | - |

## Refusals

The sentence each numbered no is refused with.

1. "a URDF stays on this computer: the remote keeps a model (.xbf), a STEP (.step, .stp), an STL (.stl), a 3MF (.3mf), a GLB (.glb) and a DXF (.dxf)"
2. "an SRDF stays on this computer: the remote keeps a model (.xbf), a STEP (.step, .stp), an STL (.stl), a 3MF (.3mf), a GLB (.glb) and a DXF (.dxf)"
3. "a KiCad board stays on this computer: the remote keeps a model (.xbf), a STEP (.step, .stp), an STL (.stl), a 3MF (.3mf), a GLB (.glb) and a DXF (.dxf)"
4. "a KiCad schematic stays on this computer: the remote keeps a model (.xbf), a STEP (.step, .stp), an STL (.stl), a 3MF (.3mf), a GLB (.glb) and a DXF (.dxf)"
5. "a GSL model stays on this computer: the remote keeps a model (.xbf), a STEP (.step, .stp), an STL (.stl), a 3MF (.3mf), a GLB (.glb) and a DXF (.dxf)"
6. "cad fea takes a file of this computer's, which it solves here"
7. "preview needs a model built at other values of its parameters, which the hosted service has none of"
8. "open in needs the apps a computer opens a document's files in, which the hosted service has none of"
