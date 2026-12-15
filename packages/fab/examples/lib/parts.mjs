// Writes the example parts into examples/out/. The repository tracks no CAD
// files, so every example makes the part it needs before it runs.
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const out = (name) => {
  const dir = new URL("../out/", import.meta.url);
  mkdirSync(dir, { recursive: true });
  return fileURLToPath(new URL(name, dir));
};

/** A 60 x 40 mm plate outline with a 6 mm hole in the middle, as a DXF in millimetres. */
export function writePlateDxf() {
  const [X, Y] = [60, 40];
  const corners = [[0, 0], [X, 0], [X, Y], [0, Y]];
  const lines = corners.map(([x1, y1], i) => {
    const [x2, y2] = corners[(i + 1) % 4];
    return `0\nLINE\n8\n0\n10\n${x1}\n20\n${y1}\n11\n${x2}\n21\n${y2}`;
  });
  const circle = `0\nCIRCLE\n8\n0\n10\n${X / 2}\n20\n${Y / 2}\n40\n3`;
  // Millimetres, said twice: $INSUNITS = 4 and $MEASUREMENT = 1 (metric). Vendors read one or the other.
  const header = "0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n9\n$MEASUREMENT\n70\n1\n0\nENDSEC";
  const path = out("plate.dxf");
  writeFileSync(path, `${header}\n0\nSECTION\n2\nENTITIES\n${[...lines, circle].join("\n")}\n0\nENDSEC\n0\nEOF\n`);
  return { path, sizeMm: [X, Y, 3] };
}

/** A closed solid as ASCII STL: `profile` is a counter-clockwise outline in X and Z, extruded `depth` along Y. */
function extrudedStl(name, profile, triangles, depth) {
  const at = ([x, z], y) => [x, y, z];
  const facets = [];
  const facet = (a, b, c) => {
    const [u, v] = [b.map((n, i) => n - a[i]), c.map((n, i) => n - a[i])];
    const normal = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    const length = Math.hypot(...normal);
    facets.push(
      `  facet normal ${normal.map((n) => n / length).join(" ")}\n    outer loop\n` +
        [a, b, c].map((p) => `      vertex ${p.join(" ")}`).join("\n") +
        "\n    endloop\n  endfacet",
    );
  };
  for (const [i, j, k] of triangles) {
    facet(at(profile[i], 0), at(profile[j], 0), at(profile[k], 0));
    facet(at(profile[i], depth), at(profile[k], depth), at(profile[j], depth));
  }
  profile.forEach((p, i) => {
    const q = profile[(i + 1) % profile.length];
    facet(at(p, 0), at(q, depth), at(q, 0));
    facet(at(p, 0), at(p, depth), at(q, depth));
  });
  return `solid ${name}\n${facets.join("\n")}\nendsolid ${name}\n`;
}

/** The plate as a solid, 60 x 40 x 3 mm, without the hole. */
export function writePlateStl() {
  const path = out("plate.stl");
  writeFileSync(path, extrudedStl("plate", [[0, 0], [60, 0], [60, 3], [0, 3]], [[0, 1, 2], [0, 2, 3]], 40));
  return { path, sizeMm: [60, 40, 3] };
}

/** An L bracket: 40 mm base, 30 mm upright, 20 mm wide, 4 mm thick. Millimetres. */
export function writeBracketStl() {
  const profile = [[0, 0], [40, 0], [40, 4], [4, 4], [4, 30], [0, 30]];
  const path = out("bracket.stl");
  writeFileSync(path, extrudedStl("bracket", profile, [[0, 1, 2], [0, 2, 3], [0, 3, 5], [3, 4, 5]], 20));
  return { path, sizeMm: [40, 20, 30] };
}
