#!/usr/bin/env node
// cad.fun's logos, drawn in pixels: the block letters of the logo `cad plugin install` builds in a terminal
// (packages/cad/src/cad/_plugin/terminal.py), traced the way it traces them, one ray a pixel, with its colours and
// its shading, and written beside this file as SVG of whole pixels, PNG and ICO. Three candidates, each a mark, a
// mark for small sizes, a lockup and a hero for a light and for a dark page (README.md says what each file is).
//
//   node apps/hosted/brand/generate.mjs           # writes every file again, the same bytes each run
//   node apps/hosted/brand/generate.mjs --check   # fails where a file here is not what this draws
//
// Node alone: no dependency, no network.

import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { deflateSync } from "node:zlib";

const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
const hex = (colour) => "#" + colour.map((value) => value.toString(16).padStart(2, "0")).join("");
const palette = (front, top, side, edge) => (
  { front: front.map(rgb), top: top.map(rgb), side: side.map(rgb), edge: rgb(edge) });

// The terminal logo's view and colours: its faces' gradients, its edges, and the sketch's grid.
const SLANT = 0.42; // the oblique view: a depth of 2 shows 0.84 right and 0.84 up
const DEPTH = 2;
const SCALE = 5; // pixels to a unit: the larger of the two sizes the terminal draws, and the marks' here
const WORD_SCALE = 6; // the words': every half unit is 3 whole pixels, and the word 29 pixels high, a header's logo
const BLUE = palette(["#39b0e9", "#249ddd", "#1785bf"], ["#94d9fa", "#51ade1"], ["#258cc5", "#0b5887"], "#123e59");
const GRID = rgb("#3b6e8c");
// cad.fun's own: the blue's lighter tints for a dot that stays in the logo's colours, an orange for the one that
// does not, the dark ground a terminal gives the logo, and the grid's dots on a light page.
const LIGHT = palette(["#94d9fa", "#7fcbf3", "#51ade1"], ["#d1f1ff", "#94d9fa"], ["#39b0e9", "#1785bf"], "#123e59");
const ORANGE = palette(["#ffb347", "#ff9a2e", "#ec7d12"], ["#ffe0a6", "#ffc163"], ["#d96c0c", "#9c4504"], "#5a2a06");
const GROUND = rgb("#071924");
const GRID_ON_LIGHT = rgb("#a9c3d2");

// C, A and D as the terminal logo draws them: loops, y down, each letter 3 wide and 4 high. F, U, N and the dot are
// drawn to the same rules: strokes of 1 or 1.5, corners cut by 0.5, every point on the half unit. The dot is a
// square as wide as the C's stroke.
const LETTERS = {
  C: [[[0, 0], [3, 0], [3, 1.5], [1.5, 1.5], [1.5, 2.5], [3, 2.5], [3, 4], [0, 4]]],
  A: [[[0, 0.5], [0.5, 0], [2.5, 0], [3, 0.5], [3, 4], [2, 4], [2, 3.5], [1, 3.5], [1, 4], [0, 4]],
    [[1, 1.5], [1, 2.5], [2, 2.5], [2, 1.5]]],
  D: [[[0, 0], [2.5, 0], [3, 0.5], [3, 3.5], [2.5, 4], [0, 4]], [[1, 1.5], [1, 2.5], [2, 2.5], [2, 1.5]]],
  F: [[[0, 0], [3, 0], [3, 1], [1.5, 1], [1.5, 1.5], [2.5, 1.5], [2.5, 2.5], [1.5, 2.5], [1.5, 4], [0, 4]]],
  U: [[[0, 0], [1, 0], [1, 2.5], [2, 2.5], [2, 0], [3, 0], [3, 3.5], [2.5, 4], [0.5, 4], [0, 3.5]]],
  N: [[[0, 0], [1, 0], [2, 1.5], [2, 0], [3, 0], [3, 4], [2, 4], [1, 2.5], [1, 4], [0, 4]]],
  ".": [[[0, 2.5], [1.5, 2.5], [1.5, 4], [0, 4]]],
};
const DOT = 1.5;
// The C and the dot for 16 pixels, drawn in pixels: 9 by 12 and 3 by 3, every edge on a pixel's edge.
const SMALL = {
  C: [[[0, 0], [9, 0], [9, 4], [4, 4], [4, 8], [9, 8], [9, 12], [0, 12]]],
  ".": [[[0, 9], [3, 9], [3, 12], [0, 12]]],
};

// Python's round(): a half goes to the even number, so a colour here is the terminal's to the last bit.
function round(value) {
  const floor = Math.floor(value);
  const rest = value - floor;
  if (rest !== 0.5) return rest > 0.5 ? floor + 1 : floor;
  return floor % 2 ? floor + 1 : floor;
}
const clamp = (value) => Math.min(1, Math.max(0, value));
const mix = (one, other, amount) => one.map((value, at) => round(value + (other[at] - value) * clamp(amount)));
function ramp(stops, at) {
  at = clamp(at) * (stops.length - 1);
  const index = Math.min(Math.floor(at), stops.length - 2);
  return mix(stops[index], stops[index + 1], at - index);
}
const ease = (at) => 1 - (1 - clamp(at)) ** 3;
const edgesOf = (loop) => loop.map((point, at) => [point, loop[(at + 1) % loop.length]]);
function inside(loops, x, y) {
  let hit = false;
  for (const loop of loops) {
    for (const [[ax, ay], [bx, by]] of edgesOf(loop)) {
      if ((ay > y) !== (by > y) && x < ax + ((y - ay) * (bx - ax)) / (by - ay)) hit = !hit;
    }
  }
  return hit;
}

/** Letters set in a line from `x`: the shapes `trace` draws. A shape is its loops, where it stands, how deep it is
 * extruded and its colours; `dot` is what the dot differs by. */
function line(text, { x = 0, y = 0, depth = DEPTH, colours = BLUE, dot = {} } = {}) {
  const shapes = [];
  for (const letter of text) {
    const isDot = letter === ".";
    shapes.push({ loops: LETTERS[letter], x, y, depth, colours, ...(isDot ? dot : {}) });
    x += (isDot ? DOT : 3) + 0.5;
  }
  return shapes;
}

// What a pixel's ray meets: a front face, or the first side face and how deep it is. A ray that starts on a wall
// meets it (z of 0): the terminal lets that ray through, which leaves a slit a pixel wide down the wall wherever a
// pixel's middle falls on one, and a logo on a page must not show the page through itself.
function hit(shapes, u, v, slant) {
  let best = null;
  for (const [index, shape] of shapes.entries()) {
    const x = u - shape.x;
    const y = v - shape.y;
    if (inside(shape.loops, x, y)) return { z: 0, index, normal: null, x, y };
    // Deeper is (x, y) + z * (-slant, slant): the first edge that line crosses is the face it meets.
    for (const loop of shape.loops) {
      for (const [[ax, ay], [bx, by]] of edgesOf(loop)) {
        const ex = bx - ax;
        const ey = by - ay;
        const det = slant * ey + slant * ex;
        if (Math.abs(det) < 1e-12) continue; // a face seen edge on
        const rx = ax - x;
        const ry = ay - y;
        const z = (ex * ry - ey * rx) / det;
        const along = (-slant * ry - slant * rx) / det;
        if (z > -1e-9 && along >= 0 && along <= 1 && z <= shape.depth + 1e-9 && (best === null || z < best.z)) {
          const length = Math.hypot(ex, ey);
          let nx = ey / length;
          let ny = -ex / length;
          if (nx - ny < 0) [nx, ny] = [-nx, -ny]; // the face's side the view sees
          best = { z, index, normal: [nx, ny], x: x - slant * z, y: y + slant * z };
        }
      }
    }
  }
  return best;
}

const sameFace = (one, other) => one.every((value, at) => value === other[at]);
function lessFace(one, other) {
  for (let at = 0; at < 3; at++) if (one[at] !== other[at]) return one[at] < other[at];
  return false;
}

/** The shapes in pixels, `scale` to a unit, `cols` by `rows`, the front plane's origin at the pixel (`left`,
 * `top`): rows of colours ([r, g, b], or null where nothing is), each face shaded as the terminal logo shades it and
 * the model's edges drawn dark. `flat` gives a face one colour, and `edges: "outline"` draws the outer edge alone:
 * what 16 pixels have room for. Each pixel's hit rides along as `hits`, for the animation. */
function trace(shapes, { scale = SCALE, cols, rows, left = 0, top = 0, slant = SLANT, flat = false, edges = "all" }) {
  const hits = [];
  const colours = [];
  const faces = [];
  for (let py = 0; py < rows; py++) {
    hits.push([]);
    colours.push([]);
    faces.push([]);
    for (let px = 0; px < cols; px++) {
      const found = hit(shapes, (px + 0.5 - left) / scale, (py + 0.5 - top) / scale, slant);
      hits[py].push(found);
      if (found === null) {
        colours[py].push(null);
        faces[py].push(null);
        continue;
      }
      const shape = shapes[found.index];
      const [across, down] = shape.cell ?? [3, 4];
      const shade = flat ? 0.5 : (found.x / across + found.y / down) / 2;
      if (found.normal === null) {
        colours[py].push(ramp(shape.colours.front, shade));
        faces[py].push([found.index, 2, 2]);
      } else {
        const up = Math.max(0, -found.normal[1]);
        const right = Math.max(0, found.normal[0]);
        colours[py].push(mix(ramp(shape.colours.side, shade), ramp(shape.colours.top, shade), up / (up + right)));
        faces[py].push([found.index, Math.round(found.normal[0] * 100) / 100, Math.round(found.normal[1] * 100) / 100]);
      }
    }
  }
  const drawn = colours.map((row) => [...row]);
  for (let py = 0; py < rows; py++) {
    for (let px = 0; px < cols; px++) {
      const face = faces[py][px];
      if (face === null || shapes[face[0]].outline === false) continue;
      for (const [qx, qy] of [[px + 1, py], [px, py + 1], [px - 1, py], [px, py - 1]]) {
        const other = qy >= 0 && qy < rows && qx >= 0 && qx < cols ? faces[qy][qx] : null;
        // One pixel an edge, on one side of it.
        if (other === null || (edges === "all" && !sameFace(other, face) && lessFace(other, face))) {
          drawn[py][px] = shapes[face[0]].colours.edge;
          break;
        }
      }
    }
  }
  drawn.hits = hits;
  return drawn;
}

const blank = (cols, rows) => Array.from({ length: rows }, () => Array(cols).fill(null));
function place(canvas, pixels, left = 0, top = 0) {
  pixels.forEach((row, py) => row.forEach((colour, px) => {
    if (colour !== null && canvas[py + top]?.[px + left] !== undefined) canvas[py + top][px + left] = colour;
  }));
  return canvas;
}
/** The sketch's grid: a dot on every empty pixel a unit from the next, counted from the front plane's origin. */
function dots(canvas, colour, { left, top }, step = SCALE) {
  const first = Math.ceil(top - 0.5); // the first row of pixels the plane holds
  canvas.forEach((row, py) => row.forEach((value, px) => {
    if (value === null && (px - left) % step === 0 && (py - first) % step === 0) row[px] = colour;
  }));
  return canvas;
}
function bounds(pixels) {
  let x0 = Infinity, y0 = Infinity, x1 = -1, y1 = -1;
  pixels.forEach((row, py) => row.forEach((value, px) => {
    if (value === null) return;
    [x0, x1, y0, y1] = [Math.min(x0, px), Math.max(x1, px), Math.min(y0, py), Math.max(y1, py)];
  }));
  return { x0, y0, cols: x1 - x0 + 1, rows: y1 - y0 + 1 };
}

/** The shapes, `width` by `height` units, traced as tight as they and the `sketched` shapes beside them draw, with
 * `pad` clear pixels around. The front plane starts where the terminal starts it, a depth's rise from the top, so
 * the terminal's letters come out as its own pixels (but for the slits `hit` closes). `origin` is the pixel the
 * plane starts at. */
function drawing(shapes, width, height, { pad = 0, sketched = [], ...options } = {}) {
  const scale = options.scale ?? SCALE;
  const lift = DEPTH * (options.slant ?? SLANT) * scale;
  const rough = { cols: Math.ceil(width * scale + lift) + 2, rows: Math.ceil(height * scale + lift) + 2 };
  const all = [...shapes, ...sketched.map((shape) => ({ ...shape, depth: 0 }))];
  const box = bounds(trace(all, { ...options, ...rough, top: lift }));
  const origin = { left: pad - box.x0, top: pad + lift - box.y0 };
  const pixels = trace(shapes, { ...options, cols: box.cols + pad * 2, rows: box.rows + pad * 2, ...origin });
  pixels.origin = origin;
  return pixels;
}
/** The same, in the middle of a square of `size` pixels. */
function square(shapes, width, height, size, options = {}) {
  const tight = drawing(shapes, width, height, options);
  const left = Math.floor((size - tight[0].length) / 2) + tight.origin.left;
  const top = Math.floor((size - tight.length) / 2) + tight.origin.top;
  const pixels = trace(shapes, { ...options, cols: size, rows: size, left, top });
  pixels.origin = { left, top };
  return pixels;
}

// The outlines of the shapes' front faces alone: the sketch the terminal logo starts from.
function sketch(shapes, like, colour, scale) {
  const fronts = shapes.map((shape) => ({ ...shape, depth: 0 }));
  const flat = trace(fronts, { scale, cols: like[0].length, rows: like.length, ...like.origin });
  return flat.map((row, py) => row.map((value, px) => (value !== null && isEdge(flat, px, py) ? colour : null)));
}
// Whether a pixel has nothing on one of its four sides.
const isEdge = (pixels, px, py) => [[1, 0], [0, 1], [-1, 0], [0, -1]]
  .some(([dx, dy]) => (pixels[py + dy]?.[px + dx] ?? null) === null);

// ---------------------------------------------------------------------------------------------------------------
// The candidates. Each is { mark, small, lockup: { light, dark }, hero: { light, dark } }, a drawing a
// { pixels, background }.

const WORD = 22.5; // CAD.FUN's width in units: six letters, the dot, and a gap of 0.5 between each

function smallMark(dotColours, background = null) {
  const shapes = [
    { loops: SMALL.C, x: 0, y: 0, depth: 4, colours: BLUE },
    { loops: SMALL["."], x: 10, y: 0, depth: 2, colours: dotColours, outline: false },
  ];
  const pixels = square(shapes, 13, 12, 16, { scale: 1, slant: 0.5, flat: true, edges: "outline" });
  return { pixels, background };
}
const cDot = (dotColours) => line("C.", { dot: { colours: dotColours } });
const C_DOT = 3 + 0.5 + DOT; // its width in units
// A lockup and its hero for each page: the word as tight as it draws, and the same with a unit of the sketch's grid
// around it. `drawn` are the letters left as a sketch, in the line a page gives them.
function word(shapes, drawn = [], lines = {}) {
  const made = { lockup: {}, hero: {} };
  for (const [page, grid] of [["light", GRID_ON_LIGHT], ["dark", GRID]]) {
    const tight = drawing(shapes, WORD, 4, { scale: WORD_SCALE, sketched: drawn });
    made.lockup[page] = { pixels: place(sketch(drawn, tight, lines[page], WORD_SCALE), tight) };
    const roomy = drawing(shapes, WORD, 4, { scale: WORD_SCALE, sketched: drawn, pad: WORD_SCALE });
    const onGrid = place(sketch(drawn, roomy, lines[page], WORD_SCALE), roomy);
    made.hero[page] = { pixels: dots(onGrid, grid, roomy.origin, WORD_SCALE) };
  }
  return made;
}

function candidates() {
  // blocks: the terminal logo's own letters and colours, carried on through the dot and FUN.
  const blocks = {
    mark: { pixels: square(cDot(LIGHT), C_DOT, 4, 32) },
    small: smallMark(LIGHT),
    ...word(line("CAD.FUN", { dot: { colours: LIGHT } })),
  };
  // sketch: CAD built, an orange dot, and FUN still the sketch the terminal logo starts from; the mark stands on
  // the terminal's dark ground and the sketch's grid.
  const markOnGrid = square(cDot(ORANGE), C_DOT, 4, 32);
  const built = line("CAD.", { dot: { colours: ORANGE } });
  const drawn = line("FUN", { x: 12.5 });
  const sketchWord = {
    mark: {
      pixels: dots(place(blank(32, 32), markOnGrid), GRID, markOnGrid.origin),
      background: GROUND,
      corner: 2,
      traced: markOnGrid,
    },
    small: { ...smallMark(ORANGE, GROUND), corner: 1 },
    ...word(built, drawn, { light: BLUE.front[2], dark: BLUE.front[0] }),
  };
  // twotone: CAD in the logo's blue, the dot and FUN in orange; the mark is the word on two lines.
  const twotone = {
    mark: {
      pixels: square(
        [...line("CAD"), ...line(".", { x: 10.5, colours: ORANGE }), ...line("FUN", { y: 5, colours: ORANGE })],
        10.5 + DOT, 9, 64, { scale: 4 }),
    },
    small: smallMark(ORANGE),
    ...word([...line("CAD"), ...line(".FUN", { x: 10.5, colours: ORANGE })]),
  };
  return { blocks, sketch: sketchWord, twotone };
}

// ---------------------------------------------------------------------------------------------------------------
// Files.

// A row's runs of one colour as rectangles, one path a colour.
function paths(pixels) {
  const runs = new Map();
  pixels.forEach((row, py) => {
    for (let px = 0; px < row.length;) {
      let end = px + 1;
      if (row[px] === null) { px = end; continue; }
      const fill = hex(row[px]);
      while (end < row.length && row[end] !== null && hex(row[end]) === fill) end++;
      runs.set(fill, (runs.get(fill) ?? "") + `M${px} ${py}h${end - px}v1h-${end - px}z`);
      px = end;
    }
  });
  return [...runs].map(([fill, d]) => `<path fill="${fill}" d="${d}"/>`).join("");
}
// How far a tile's row stands in from the side: its corners are cut in steps, `corner` pixels deep.
const inset = (row, rows, corner) => Math.max(0, corner - Math.min(row, rows - 1 - row));
function ground(cols, rows, colour, corner = 0) {
  if (!colour) return "";
  const run = (row, height) => {
    const [from, wide] = [inset(row, rows, corner), cols - 2 * inset(row, rows, corner)];
    return `M${from} ${row}h${wide}v${height}h-${wide}z`;
  };
  const d = corner ? Array.from({ length: rows }, (_, row) => run(row, 1)).join("") : run(0, rows);
  return `<path fill="${hex(colour)}" d="${d}"/>`;
}
function svgOpen(cols, rows) {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${cols} ${rows}" width="${cols}" height="${rows}" `
    + 'shape-rendering="crispEdges" role="img" aria-label="cad.fun"><title>cad.fun</title>';
}
/** SVG of whole pixels, a pixel one unit of its box. A drawing's `background` is the tile it stands on, its corners
 * cut `corner` pixels. */
function svg({ pixels, background = null, corner = 0 }) {
  const [cols, rows] = [pixels[0].length, pixels.length];
  return svgOpen(cols, rows) + ground(cols, rows, background, corner) + paths(pixels) + "</svg>\n";
}

/** The mark built as the terminal builds its logo, in about a second: the grid's dots, the front faces' outlines
 * sketched round, the faces filled, and the letters extruded from the front back. It plays once; a reader who
 * prefers reduced motion gets the mark as it ends. */
function animated({ pixels, background, corner, traced }, shapes) {
  const [cols, rows] = [pixels[0].length, pixels.length];
  const FRAME = 1 / 30;
  const [SKETCH, FILL, EXTRUDE] = [0.45, 0.15, 0.55]; // the terminal's seconds for each
  const only = (keep) => traced.map((row, py) => row.map((colour, px) => {
    const found = traced.hits[py][px];
    return found && keep(found, px, py) ? colour : null;
  }));
  const front = only((found) => found.z === 0);
  // How far round its loop a point of an outline is, 0 to 1: the terminal traces every loop at once.
  const round = (found) => {
    let best = [Infinity, 0];
    for (const loop of shapes[found.index].loops) {
      const sides = edgesOf(loop);
      const total = sides.reduce((sum, [[ax, ay], [bx, by]]) => sum + Math.hypot(bx - ax, by - ay), 0);
      let before = 0;
      for (const [[ax, ay], [bx, by]] of sides) {
        const length = Math.hypot(bx - ax, by - ay);
        const along = clamp(((found.x - ax) * (bx - ax) + (found.y - ay) * (by - ay)) / length ** 2);
        const away = Math.hypot(found.x - ax - (bx - ax) * along, found.y - ay - (by - ay) * along);
        if (away < best[0]) best = [away, (before + along * length) / total];
        before += length;
      }
    }
    return best[1];
  };
  const unease = (done) => 1 - (1 - clamp(done)) ** (1 / 3); // when `ease` reaches `done`
  const steps = (count, when, keep) => Array.from({ length: count }, (_, step) => {
    const at = (found) => Math.min(count - 1, Math.floor(when(found) * count));
    const drawn = paths(only((found, px, py) => keep(found, px, py) && at(found) === step));
    return drawn && `<g class="p" style="animation-delay:${(step * FRAME).toFixed(3)}s">${drawn}</g>`;
  }).join("");
  const onOutline = (found, px, py) => found.z === 0 && isEdge(front, px, py);
  const outline = steps(Math.round(SKETCH / FRAME), (found) => unease(round(found)), onOutline)
    .replace(/fill="#[0-9a-f]{6}"/g, `fill="${hex(BLUE.front[0])}"`);
  const later = (_, delay) => `animation-delay:${(SKETCH + FILL + Number(delay)).toFixed(3)}s`;
  const sides = steps(Math.round(EXTRUDE / FRAME), (found) => unease(found.z / DEPTH), (found) => found.z > 0)
    .replace(/animation-delay:([\d.]+)s/g, later);
  const grid = paths(dots(blank(cols, rows), GRID, traced.origin));
  return svgOpen(cols, rows)
    + "<style>@keyframes on{from{opacity:0}}"
    + `.p{animation:on ${FRAME.toFixed(3)}s linear both}.g{animation:on ${FILL}s linear both}`
    + `.f{animation:on ${FILL}s linear ${SKETCH}s both}`
    + "@media (prefers-reduced-motion:reduce){.p,.g,.f{animation:none}}</style>"
    + ground(cols, rows, background, corner)
    + `<g class="g">${grid}</g>${outline}<g class="f">${paths(front)}</g>${sides}</svg>\n`;
}

const CRC = Array.from({ length: 256 }, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
  return n >>> 0;
});
function crc(bytes) {
  let value = 0xffffffff;
  for (const byte of bytes) value = CRC[(value ^ byte) & 0xff] ^ (value >>> 8);
  return (value ^ 0xffffffff) >>> 0;
}
/** A PNG of a drawing, each of its pixels `times` across, `margin` pixels of its background around it. */
function png({ pixels, background = null, corner = 0 }, times = 1, margin = 0) {
  const cols = pixels[0].length * times + margin * 2;
  const rows = pixels.length * times + margin * 2;
  const raw = Buffer.alloc(rows * (cols * 4 + 1));
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      const [px, py] = [Math.floor((x - margin) / times), Math.floor((y - margin) / times)];
      const cut = Math.min(px, pixels[0].length - 1 - px) < inset(py, pixels.length, corner);
      const colour = pixels[py]?.[px] ?? (cut ? null : background);
      if (colour) raw.set([...colour, 255], y * (cols * 4 + 1) + 1 + x * 4);
    }
  }
  const chunk = (type, data) => {
    const body = Buffer.concat([Buffer.from(type), data]);
    const sized = Buffer.alloc(body.length + 8);
    sized.writeUInt32BE(data.length, 0);
    body.copy(sized, 4);
    sized.writeUInt32BE(crc(body), body.length + 4);
    return sized;
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(cols, 0);
  header.writeUInt32BE(rows, 4);
  header.set([8, 6, 0, 0, 0], 8); // 8 bits a channel, RGBA
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk("IHDR", header),
    chunk("IDAT", deflateSync(raw, { level: 9 })), chunk("IEND", Buffer.alloc(0))]);
}
/** An ICO of square PNGs, [size, bytes] each. */
function ico(images) {
  const header = Buffer.alloc(6 + images.length * 16);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(images.length, 4);
  let offset = header.length;
  images.forEach(([size, bytes], at) => {
    const entry = 6 + at * 16;
    header[entry] = header[entry + 1] = size % 256;
    header.writeUInt16LE(1, entry + 4);
    header.writeUInt16LE(32, entry + 6);
    header.writeUInt32LE(bytes.length, entry + 8);
    header.writeUInt32LE(offset, entry + 12);
    offset += bytes.length;
  });
  return Buffer.concat([header, ...images.map(([, bytes]) => bytes)]);
}

/** Every file of this folder, by name: the three candidates' drawings, and the recommended one's icons. */
export function files() {
  const all = candidates();
  const made = {};
  for (const [name, { mark, small, lockup, hero }] of Object.entries(all)) {
    made[`${name}-mark.svg`] = svg(mark);
    made[`${name}-mark-small.svg`] = svg(small);
    for (const page of ["light", "dark"]) {
      made[`${name}-lockup-${page}.svg`] = svg(lockup[page]);
      made[`${name}-hero-${page}.svg`] = svg(hero[page]);
    }
  }
  // The recommended candidate's icons: its small mark for a browser's tab, its mark for a home screen, where the
  // tile fills the square and the screen cuts the corners. A size is a whole number of a drawing's pixels, and what
  // is left over is margin.
  const { mark, small } = all.sketch;
  made["sketch-mark-animated.svg"] = animated(mark, cDot(ORANGE));
  made["favicon.svg"] = svg(small);
  made["favicon-16.png"] = png(small);
  made["favicon-32.png"] = png(small, 2);
  made["favicon.ico"] = ico([[16, png(small)], [32, png(small, 2)], [48, png(small, 3)]]);
  made["apple-touch-icon.png"] = png({ ...mark, corner: 0 }, 5, 10);
  made["icon-192.png"] = png({ ...mark, corner: 0 }, 6);
  made["icon-512.png"] = png({ ...mark, corner: 0 }, 16);
  return made;
}
/** The candidates' drawings themselves, for a page that shows them. */
export { candidates, png };

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const here = dirname(fileURLToPath(import.meta.url));
  const check = process.argv.includes("--check");
  const stale = [];
  for (const [name, content] of Object.entries(files())) {
    const path = join(here, name);
    const bytes = Buffer.from(content);
    if (!check) writeFileSync(path, bytes);
    else if (!existsSync(path) || !readFileSync(path).equals(bytes)) stale.push(name);
  }
  if (stale.length) {
    console.error(`Not what generate.mjs draws: ${stale.join(", ")}. Run node apps/hosted/brand/generate.mjs.`);
    process.exit(1);
  }
  console.log(check ? "Every file is what generate.mjs draws." : `Wrote the logos' files into ${here}`);
}
