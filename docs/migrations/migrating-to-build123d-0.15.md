# Migrating model code to build123d 0.15 (nanocct)

`cad[build123d]` moves from build123d 0.14 on OCP (`cadquery-ocp-novtk` 8.0.x, OpenCascade 8.0.1) to build123d
0.15 on nanocct (`nanocct` 8.0.x, OpenCascade 8.0.2). nanocct is another Python binding of the same OpenCascade: the
same packages, classes and methods, bound with nanobind. A model that uses build123d alone meets only
[what build123d 0.15 itself does differently](#what-build123d-015-itself-does-differently). A model that imports `OCP`
itself stops at that import, and needs the edits below. build123d's
[release notes](https://github.com/build123d/build123d/releases/tag/v0.15.0) have the full list.

cad needs Python 3.12 or later now: nanocct has one wheel per system for every Python from 3.12 up, and none for 3.11.
An installation cad made itself already runs on a newer Python.

## How it shows up

A model that imports OCP stops at the import, as Python says it, then one line from cad naming this guide:

```
ModuleNotFoundError: No module named 'OCP'
OCP is no longer installed: build123d 0.15 runs on nanocct, so import the same names from nanocct (`from nanocct.gp import gp_Pnt`): https://github.com/earthtojake/text-to-cad/blob/main/docs/migrations/migrating-to-build123d-0.15.md
```

cad keeps no `OCP` module that stands in for nanocct: the two bindings differ in what a few calls return
(below), and a model that ran on a stand-in would fail later, further from the cause.

## The imports

| OCP | nanocct |
| --- | --- |
| `from OCP.gp import gp_Pnt` (any package: `OCP.X`) | `from nanocct.gp import gp_Pnt` (`nanocct.X`) |
| `from OCP.TopoDS import TopoDS` then `TopoDS.Face(shape)` | `import nanocct.TopoDS as TopoDS` then `TopoDS.Face(shape)`: the downcasts are functions of the module |
| `from OCP.collections import List_TopoDS_Shape` | `from nanocct.NCollection import NCollection_List` and `from nanocct.TopoDS import TopoDS_Shape`, then `NCollection_List[TopoDS_Shape]()` |
| `IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()` | `NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()` (the hasher from `nanocct.TopTools`) |
| `IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()` | `NCollection_IndexedDataMap[TopoDS_Shape, NCollection_List[TopoDS_Shape], TopTools_ShapeMapHasher]()` |
| `Array1_double(1, n)`, `Array1_int(1, n)`, `Array2_gp_Pnt(1, u, 1, v)`, `HArray1_gp_Pnt(1, n)` | `NCollection_Array1[float](1, n)`, `NCollection_Array1[int](1, n)`, `NCollection_Array2[gp_Pnt](1, u, 1, v)`, `NCollection_HArray1[gp_Pnt](1, n)` |
| `ShapeUpgrade_UnifySameDomain` from `OCP.ShapeUpgrade` | The same class from `nanocct.ShapeUpgrade`. build123d itself now unifies with `nanocct.AddOns.ShapeClean`'s, which repairs seams OpenCascade's leaves, and lacks some of its setters |

Static methods keep their `_s` suffix (`BRepBndLib.Add_s`, `BRepGProp.VolumeProperties_s`), and a collection's
methods are unchanged (`.Append`, `.Extent()`, `.FindKey(i)`, `.FindFromIndex(i)`). A shape's `.wrapped` is a
nanocct object.

## Calls that return something else

| OCP | nanocct |
| --- | --- |
| An out-parameter passed in and filled: `found = label.FindAttribute(guid, attribute)` | Returned: `found, attribute = label.FindAttribute(guid)` |
| `curve = BRep_Tool.Curve_s(edge, float(), float())` | `curve, first, last = BRep_Tool.Curve_s(edge)` |
| `BinTools.Write_s(shape, stream)`, `BRepTools.Write_s(shape, stream)` | `data = BinTools.Write_s(shape)` (bytes), `text = BRepTools.Write_s(shape)` (str); a file name still writes the file |
| `application.Open(stream, document)` on a `TDocStd_Application` | `status, document = application.Open(stream, None)`: given no document, nanocct returns the one the read makes |
| `xmin, ymin, zmin, xmax, ymax, zmax = box.Get()` was unbound (OCP 8) | `limits = box.Get()`, then `limits.Xmin` ... `limits.Zmax` |
| `result.Status()` of a `BRepCheck_Result` was unbound (OCP 8) | A list of `BRepCheck_Status`: `list(result.Status())` |
| `point.Coord()` filled three floats | Returns a `gp_XYZ`; read `point.X()`, `point.Y()`, `point.Z()` |

Enumerations are Python `IntEnum`s (`TopAbs_FACE == 4`). OpenCascade's exceptions are Python ones:
`Standard_Failure` is a `RuntimeError`, and a failure names `nanocct.Standard.Standard_DomainError` where it named
`OCP.Standard.Standard_DomainError`.

A list holds its elements while Python holds one of them: `RemoveFirst()` or `Clear()` on a list whose element a
variable still holds raises `BufferError`. Copy what you keep (`list(shapes)`) before you change the list.

## What build123d 0.15 itself does differently

A few of build123d's own calls behave differently from 0.14. A call 0.15 refuses, where 0.14 took it:

| 0.14 | 0.15 |
| --- | --- |
| `sweep(section, path, True, ...)`: options after `path` by position | By keyword. `binormal=` is a direction now: pass an `Edge` or `Wire` to follow as `guide=` |
| `Line(-5, 5)`, `Polyline(0, 1, 2)`: a bare number as a point | Write the points out, `Line((-5, 0), (5, 0))`. A list of numbers is one point, as a tuple is |
| `Circle(radius, arc_size, align)`, `JernArc(start, tangent, radius, arc_size, mode)` | `align=` and `mode=` by keyword: each gained a parameter before them |

Deprecated, to be removed in build123d 1.0, with a warning at the model's line: `is_frenet=True` (now
`frame=SweepFrame.FRENET`; `is_frenet=False` is the default, leave it out), and `find_intersection_points` (now
`shape.intersect(axis).vertices().sort_by(axis)`). Where the normals are wanted too, give `normal_at` the point as a
`Vector`: `face.normal_at(Vector(vertex))`. Given the `Vertex` itself it answers the normal at the face's centre.

The ones the models in this repository met:

- **Sweeps are made to 1e-6 by default** (`tolerance=`, which `sweep` and `Solid.sweep_multi` now take), where 0.14
  left OpenCascade's own 1e-4. A multi-section sweep that closed into a solid at 1e-4 can refuse at 1e-6
  (`StdFail_NotDone: BRepOffsetAPI_MakePipeShell::MakeSolid`): pass `tolerance=1e-4`. `is_frenet=True` is
  `frame=SweepFrame.FRENET`; the old keyword still works and warns.
- **A fillet that leaves a vertex tolerance past a tenth of its radius is refused** (`ValueError: Failed creating a
  fillet ...`): 0.14 returned it, a blend later operations could crash on. Use a larger radius or leave that edge sharp.
- **Inertia and moments weigh a part by its material**: with a material, `matrix_of_inertia`,
  `principal_properties` and `static_moments` are in grams and millimetres (a 10 mm aluminium cube's moment of
  inertia is 45, where 0.14 gave 16,667), and an assembly's `center()` is weighted by density when every part has a
  material. They raise `ValueError` when only some parts of an assembly have one. Shapes without a material are
  unchanged.
- **An empty `Compound` has no `location`**: an assembly node read from a STEP that holds no shape of its own raises
  `ValueError: An empty Compound has no location`. Test `node.is_empty` first; it places its children where its
  parent is.

## Your documents

A document built on build123d 0.14 opens, shows, is inspected and exports as it is. Its next build runs every body
again, once: the build closure keys the kernel binding and its version, and nanocct is another binding. OpenCascade
8.0.2 meshes some faces differently from 8.0.1, so a part's GLB, STL and 3MF bytes can change with no change to its
geometry; compare dimensions, volume and a snapshot, not the bytes.

`nanocct` carries its own type information: an editor and a type checker understand it with nothing more to install.
