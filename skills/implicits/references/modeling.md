# Shapes, blends and lattices in GSL

Read this before a blend whose radius or reach matters, a lattice or an infill, or a concept of a
mechanical part. The functions are the library's, read with `cad run gsl skill NAME`. This page is
what the fields they make do that their names do not say; its figures are measured on the field.

- [Blends](#blends)
- [Lattices and infill](#lattices-and-infill)
- [A quick concept](#a-quick-concept)

## Blends

`unionRound(a, b, r)`, `intersectRound` and `differenceRound` round the seam between two shapes. A
blend is also a value handed to a primitive: `boxCentered(centre, size, intersectRound(1.5))` rounds
every edge of a box, and `rectangleXYCentered(centre, size, intersectRound(8))` a profile's corners.

- **It is a fillet of radius `r` only where two true distances meet at 90 degrees.** At a sharper
  corner it fills less: at 60, 45 and 30 degrees between the faces, its surface sits 1.2, 2.5 and
  5.2 mm nearer the corner than a true fillet of `r = 3`.
- **Along two faces in one plane it bulges past them by 0.29 of its radius**, 1.76 mm for `r = 6`.
  Stand one shape on or inside the other, never flush with it, where the blend is meant for the
  corner between them.
- **A face buried inside the other body raises a bump where it comes within `r` of the surface**:
  0.18 mm for `r = 2` where a box stands 1 mm inside a plate's edge. Keep a buried face at least `r`
  from every face it is not meant to blend with, or cut the result back to the outside shape
  (`intersectSharp(blended, outside)`).
- **Both show as a size larger than the one meant**, in what `cad gsl validate` prints and in
  `bounds`.
- **It does not bridge a gap wider than 0.59 of its radius.** Two shapes meant to be one overlap, or
  a web joins them.
- **It acts on whole fields**: no one edge can be picked. Arrange the booleans so the edge is the
  only seam the blend reaches.
- **`unionRoundExact(a, b, r, a.dp, b.dp)` keeps its radius at any angle between flat faces**: at 45
  degrees its surface is the true fillet's, where `unionRound`'s is 2.5 mm short. A part whose every
  fillet has to be exact is the cad skill's.

## Lattices and infill

`grip.gsl`, an infill that follows a blended skin:

```gsl
@scene(120)

// A grip: two balls blended into one body, a skin over a gyroid infill.
@range(14, 26) ballR = 20.0;
@range(4, 16) blendR = 10.0;
@range(1.2, 4) skinT = 2.0;
@range(8, 14) cell = 9.0;

body = unionRound(sphere([-18, 0, 0], ballR), sphere([22, 0, 0], ballR * 0.8), blendR);
skin = shell(body, skinT, -1);
gyroid = lattice.solidify(normalizeField(tpms.gyroid([cell, cell, cell])), 0, 1.0);
infill = intersectSharp(gyroid, body + skinT / 2);

grip = intersectSharp(unionRound(skin, infill, 1), body);
return grip;
```

- **The families** are packages: `tpms` (gyroid, Schwarz, diamond), `beam` (octet, bcc, fcc, Kelvin
  struts), `honeycomb`, `foam`, `spinodoid`. Each gives a thin skeleton or surface that
  `lattice.solidify` thickens: `cad run gsl skill lattice tpms beam`.
- **A wall is as thick as written only where the field is a true distance.**
  `lattice.solidify(normalizeField(tpms.gyroid([8, 8, 8])), 0, 1.0)` is a sheet 0.95 mm thick; without
  `normalizeField` the same call gives 0.6 to 0.7 mm, a gyroid's field changing faster than distance.
  `lattice.solidify(beam.octet([8, 8, 8]), 0.8)` is struts of 0.8 mm radius, as written. Measure a
  wall where it matters ([wall thickness](field-queries.md#wall-thickness)).
- **A thickness that is a field grades the lattice**:
  `lattice.solidify(beam.octet([10, 10, 10]), mix(thin, thick, clamp((p.z + 20) / 40, 0, 1)))`.
- **The join to the skin decides whether it meshes.** Joined sharply (`unionSharp(skin, infill)`) the
  grip's mesh has 43 non-manifold edges, and the bare gyroid cut off at the body's surface 21. Run
  into the skin (`body + skinT / 2`) and joined by `unionRound(skin, infill, 1)`, it has none; with a
  blend of 0.5, two. A lattice with no skin is cut by `intersectRound(gyroid, body, 1)`.
- **The blend pushes through a thin skin.** At `skinT = 1.2` the grip is 0.13 mm oversize until the
  last line cuts it back to `body`.
- **A fine cell needs a finer mesh.** With a 6 or 7 mm cell the grip's mesh is non-manifold at the
  default depth and whole at `--depth 10`; hence its range from 8.
- **A lattice proves less.** `bounds` answers `"proven": false` and `volume` does not converge:
  the size is the solid body's (`"expr": "body"`), and the volume the checked mesh's.

## A quick concept

A form to look at and change in seconds while its shape is being settled, from library calls:

```gsl
@scene(140)
@range(4, 12) t = 6.0;

// Extrude: a 2D profile in XY made solid between two heights.
base = extrude(rectangleXYCentered([0, 0], [80, 50], intersectRound(6)), 0, t);

// A box with every edge rounded. It starts inside the base, not flush with its bottom.
upright = boxCentered([-34, 0, 30 + t / 4], [6, 40, 60 - t / 2], intersectRound(1.5));

// Revolve: a profile drawn in XY, turned about a line in that plane (+Y), then stood up along +Z.
tube = revolve(profileXY([[4, 0], [9, 0], [9, 12], [4, 12]]), [0, 0], [0, 1]);
boss = transform.translate(transform.rotateX(tube, pi / 2), [20, 0, t]);

// A pattern: one post at (24, 18) mirrored into four at (+-24, +-18).
posts = remap(cylinderCapped([24, 18, t / 2], [24, 18, t + 8], 3), [abs(p.x), abs(p.y), p.z]);

// A hole is a void cut down from z = 0, put on a face by a point on it and its outward normal.
hole = remap(drill.hole([drill.thru(5.5), drill.bore(9.5, 3.0)], 0), domain.axisAt([0, 15, t], [0, 0, 1]));

bracket = differenceSharp(unionRound([base, upright, boss, posts], 2), hole);
return bracket;
```

- Sizes, positions and holes are as asked: probe them. Blend radii are nominal
  ([blends](#blends)): say where one departs from the radius asked.
- A `drill` hole is open above its mouth. One whose mouth is on a face inside the part cuts on
  through every wall above it: stop it in the air above the mouth
  (`intersectSharp(hole, p.z - zStop)`).
- Repeats, polar and grid patterns are the `domain` package's, and holes, fasteners, threads and
  gears `drill`, `fastener`, `thread` and `gears`: read the package before calling it.
- A settled concept that has to be exact is modelled again in build123d with the cad skill, from the
  dimensions the `.gsl` names. The mesh never becomes a STEP.
