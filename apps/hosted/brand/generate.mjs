#!/usr/bin/env node
// cad.fun's logo, drawn in pixels: the block letters of the logo `cad plugin install` builds in a terminal
// (packages/cad/src/cad/_plugin/terminal.py), traced the way it traces them, one ray a pixel, with its colours and
// its shading: CAD in the logo's blue, the dot and FUN in its lighter one. It is written beside this file as SVG of
// whole pixels, PNG and ICO: a mark (the C alone), a mark for small sizes, a lockup, a hero for a light and for a dark
// page, each of them building itself as the terminal's logo does, a hero's then moving for as long as it is shown,
// and the icons (README.md says what each file is).
//
//   node apps/hosted/brand/generate.mjs           # writes every file again, the same bytes each run
//   node apps/hosted/brand/generate.mjs --check   # fails where a file here is not what this draws, or is not drawn
//
// Node alone: no dependency, no network.

import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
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
const SCALE = 5; // pixels to a unit: the larger of the two sizes the terminal draws
// The logo's: every half unit is 3 whole pixels, the word 29 pixels high, a header's logo, and the C 23 by 29 in the
// mark's 32.
const WORD_SCALE = 6;
const BLUE = palette(["#39b0e9", "#249ddd", "#1785bf"], ["#94d9fa", "#51ade1"], ["#258cc5", "#0b5887"], "#123e59");
const GRID = rgb("#3b6e8c");
// The lighter blue, a step up the same colours: its front faces are the blue's top faces, its side faces the blue's
// front faces, its top faces run up to the highlight of the logo's own drawing, and its edges are the blue's, which
// is what holds it on a white page.
const LIGHT = palette(["#94d9fa", "#51ade1"], ["#d1f1ff", "#94d9fa"], ["#39b0e9", "#1785bf"], "#123e59");
// The dark ground a terminal gives the logo, for an icon that must fill its square, and the grid's dots on a light
// page.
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
// The C for 16 pixels, drawn in pixels: 9 by 12, its strokes 4, every edge on a pixel's edge.
const SMALL = {
  C: [[[0, 0], [9, 0], [9, 4], [4, 4], [4, 8], [9, 8], [9, 12], [0, 12]]],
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
 * extruded and its colours. */
function line(text, { x = 0, y = 0, colours = BLUE } = {}) {
  const shapes = [];
  for (const letter of text) {
    shapes.push({ loops: LETTERS[letter], x, y, depth: DEPTH, colours });
    x += (letter === "." ? DOT : 3) + 0.5;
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

/** The shapes, `width` by `height` units, traced as tight as they draw, with `pad` clear pixels around. The front
 * plane starts where the terminal starts it, a depth's rise from the top, so the terminal's letters come out as its
 * own pixels (but for the slits `hit` closes). `origin` is the pixel the plane starts at. */
function drawing(shapes, width, height, { pad = 0, ...options } = {}) {
  const scale = options.scale ?? SCALE;
  const lift = DEPTH * (options.slant ?? SLANT) * scale;
  const rough = { cols: Math.ceil(width * scale + lift) + 2, rows: Math.ceil(height * scale + lift) + 2 };
  const box = bounds(trace(shapes, { ...options, ...rough, top: lift }));
  const origin = { left: pad - box.x0, top: pad + lift - box.y0 };
  const pixels = trace(shapes, { ...options, cols: box.cols + pad * 2, rows: box.rows + pad * 2, ...origin });
  return Object.assign(pixels, { origin, shapes, scale });
}
/** The same, in the middle of a square of `size` pixels. */
function square(shapes, width, height, size, options = {}) {
  const tight = drawing(shapes, width, height, options);
  const origin = {
    left: Math.floor((size - tight[0].length) / 2) + tight.origin.left,
    top: Math.floor((size - tight.length) / 2) + tight.origin.top,
  };
  const pixels = trace(shapes, { ...options, cols: size, rows: size, ...origin });
  return Object.assign(pixels, { origin, shapes, scale: tight.scale });
}
/** A drawing's pixels with the sketch's grid behind them. */
const onGrid = (traced, colour) => dots(traced.map((row) => [...row]), colour, traced.origin, traced.scale);
// Whether a pixel has nothing on one of its four sides.
const isEdge = (pixels, px, py) => [[1, 0], [0, 1], [-1, 0], [0, -1]]
  .some(([dx, dy]) => (pixels[py + dy]?.[px + dx] ?? null) === null);

// ---------------------------------------------------------------------------------------------------------------
// The logo. A drawing is { pixels, background }, its pixels traced: they carry what the animation needs.

/** The mark, the C alone, in the middle of its square; the same redrawn for 16 pixels, each face one colour and the
 * outer edge alone; the word, whose dot is part of the name, as tight as it draws for a header and with a unit of the
 * sketch's grid around it for a hero; and the mark on the terminal's ground and grid, for an icon that fills its
 * square. */
function logo() {
  const mark = square(line("C"), 3, 4, 32, { scale: WORD_SCALE });
  const small = square([{ loops: SMALL.C, x: 0, y: 0, depth: 4, colours: BLUE }],
    9, 12, 16, { scale: 1, slant: 0.5, flat: true, edges: "outline" });
  const letters = [...line("CAD"), ...line(".FUN", { x: 10.5, colours: LIGHT })];
  const width = 10.5 + DOT + 0.5 + 10; // CAD, the dot and FUN, a gap of 0.5 between each
  const hero = drawing(letters, width, 4, { scale: WORD_SCALE, pad: WORD_SCALE });
  return {
    mark: { pixels: mark },
    small: { pixels: small },
    lockup: { pixels: drawing(letters, width, 4, { scale: WORD_SCALE }) },
    heroLight: { pixels: hero, grid: GRID_ON_LIGHT },
    heroDark: { pixels: hero, grid: GRID },
    icon: { pixels: onGrid(mark, GRID), background: GROUND },
  };
}

// ---------------------------------------------------------------------------------------------------------------
// Files.

// The pixels' runs along each row as rectangles, by colour.
function runs(pixels) {
  const found = new Map();
  pixels.forEach((row, py) => {
    for (let px = 0; px < row.length;) {
      let end = px + 1;
      if (row[px] === null) { px = end; continue; }
      const fill = hex(row[px]);
      while (end < row.length && row[end] !== null && hex(row[end]) === fill) end++;
      found.set(fill, (found.get(fill) ?? "") + `M${px} ${py}h${end - px}v1h-${end - px}z`);
      px = end;
    }
  });
  return found;
}
const paths = (pixels) => [...runs(pixels)].map(([fill, d]) => `<path fill="${fill}" d="${d}"/>`).join("");
const ground = (cols, rows, colour) => (
  colour ? `<path fill="${hex(colour)}" d="M0 0h${cols}v${rows}h-${cols}z"/>` : "");
function svgOpen(cols, rows) {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${cols} ${rows}" width="${cols}" height="${rows}" `
    + 'shape-rendering="crispEdges" role="img" aria-label="cad.fun"><title>cad.fun</title>';
}
/** SVG of whole pixels, a pixel one unit of its box: a drawing on its `grid`'s dots, if it has one. */
function svg({ pixels, grid = null, background = null }) {
  const [cols, rows] = [pixels[0].length, pixels.length];
  const drawn = paths(grid ? onGrid(pixels, grid) : pixels);
  return svgOpen(cols, rows) + ground(cols, rows, background) + drawn + "</svg>\n";
}

/** A drawing that builds itself as the terminal builds its logo, at the terminal's pace, about 1.6 seconds: the
 * grid's dots, the front faces' outlines sketched round, the faces filled, the letters extruded from the front
 * back, and a glint across them. The dots go as the letters rise unless the drawing has a `grid` of its own. It
 * ends as the still drawing. With `loop` it then keeps moving for as long as it is shown, in the same steps: every
 * `LOOP` seconds each letter in turn sinks into the page and is extruded again, and the glint crosses them. Where a
 * reader prefers reduced motion and the browser tells the file so, it is the still drawing from the start (README.md
 * has what a page does about a browser that does not). Its classes and keyframes are named `cf-`, so a page may
 * carry the drawing in its own markup. */
function animated({ pixels: traced, grid = null }, { loop = false } = {}) {
  const [cols, rows] = [traced[0].length, traced.length];
  const { shapes, scale, hits } = traced;
  const FRAME = 1 / 30;
  const [SKETCH, FILL, EXTRUDE, GLINT] = [0.45, 0.15, 0.55, 0.45]; // the terminal's seconds for each
  const built = SKETCH + FILL + EXTRUDE;
  // The loop: its period, when it first runs, a letter's seconds going down, staying down and coming up, and how
  // long after one letter the next starts.
  const [LOOP, FIRST, SINK, FLAT, RISE, NEXT] = [7, 4.5, 0.2, 0.1, 0.4, 0.09];
  const only = (keep) => traced.map((row, py) => row.map((colour, px) => {
    const found = hits[py][px];
    return found && keep(found, px, py, colour) ? colour : null;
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
  const unease = (done) => 1 - (1 - clamp(done)) ** (1 / 3); // when the terminal's easing reaches `done`
  // The pixels `keep` holds, in the frame `when` gives each (0 to 1 of `seconds`), a group a frame; `again`, where
  // the group moves in the loop too, is when its loop first runs.
  const steps = (seconds, from, when, keep, recolour = (drawn) => drawn, again = null) => {
    const count = Math.round(seconds / FRAME);
    return Array.from({ length: count }, (_, step) => {
      const at = (found) => Math.min(count - 1, Math.floor(when(found) * count));
      const drawn = recolour(paths(only((found, px, py) => keep(found, px, py) && at(found) === step)));
      const delay = (from + step * FRAME).toFixed(3);
      return drawn && (again === null ? `<g class="cf-p" style="animation-delay:${delay}s">${drawn}</g>`
        : `<g class="cf-p cf-k${step}" style="animation-delay:${delay}s,${again.toFixed(2)}s">${drawn}</g>`);
    }).join("");
  };
  const sketchBlue = (drawn) => drawn.replace(/fill="#[0-9a-f]{6}"/g, `fill="${hex(BLUE.front[0])}"`);
  const outline = steps(SKETCH, 0, (found) => unease(round(found)),
    (found, px, py) => found.z === 0 && isEdge(front, px, py), sketchBlue);
  const depth = (found) => unease(found.z / DEPTH);
  const sides = loop
    ? shapes.map((_, letter) => steps(EXTRUDE, SKETCH + FILL, depth,
      (found) => found.z > 0 && found.index === letter, undefined, FIRST + letter * NEXT)).join("")
    : steps(EXTRUDE, SKETCH + FILL, depth, (found) => found.z > 0);
  // A letter's sides in the loop, a frame of the extrusion each: the deepest go first as it sinks and come last as
  // it rises, hidden between.
  const levels = Math.round(EXTRUDE / FRAME);
  const share = (seconds) => `${Math.max(0, (seconds / LOOP) * 100).toFixed(2)}%`;
  const sinking = loop ? Array.from({ length: levels }, (_, step) => {
    const down = SINK * (1 - (step + 1) / levels);
    const up = SINK + FLAT + RISE * ((step + 1) / levels);
    return `@keyframes cf-k${step}{${down > 0 ? `0%{visibility:visible}${share(down)}` : "0%"}{visibility:hidden}`
      + `${share(up)}{visibility:visible}}`
      + `.cf-k${step}{animation:cf-on ${FRAME.toFixed(3)}s linear both,cf-k${step} ${LOOP}s step-end infinite}`;
  }).join("") : "";
  // The glint: a band of white 0.6 of a unit to each side, leaning as the terminal's leans, that crosses the faces
  // (never the edges) a whole number of pixels a frame.
  const faces = only((found, px, py, colour) => hex(colour) !== hex(shapes[found.index].colours.edge))
    .map((row) => row.map((colour) => colour && [0, 0, 0]));
  const [half, lean, frames] = [0.6 * scale, 0.6, Math.round(GLINT / FRAME)];
  const band = new Map();
  for (let row = 0; row < rows; row++) {
    for (let px = Math.floor(-lean * row - half); px <= Math.ceil(-lean * row + half); px++) {
      const off = Math.abs(px + 0.5 + lean * row);
      if (off >= half) continue;
      const strength = (0.55 * (1 - off / half)).toFixed(2);
      band.set(strength, (band.get(strength) ?? "") + `M${px} ${row}h1v1h-1z`);
    }
  }
  const stride = Math.ceil((cols + lean * rows + 2 * half) / frames);
  const glint = `<clipPath id="cf-faces"><path d="${[...runs(faces).values()].join("")}"/></clipPath>`
    + `<g clip-path="url(#cf-faces)"><g class="cf-s" fill="#fff">`
    + [...band].map(([strength, d]) => `<path fill-opacity="${strength}" d="${d}"/>`).join("") + "</g></g>";
  const [from, to] = [`opacity:1;transform:translateX(${-half}px)`, `opacity:1;transform:translateX(${stride * frames - half}px)`];
  const crossing = (frames * FRAME).toFixed(3);
  // In the loop the glint crosses as the last letter is up again.
  const shine = FIRST + (shapes.length - 1) * NEXT + SINK + FLAT + RISE;
  const dotted = paths(dots(blank(cols, rows), grid ?? GRID, traced.origin, scale));
  const percent = (seconds) => `${((seconds / built) * 100).toFixed(1)}%`;
  return svgOpen(cols, rows)
    + "<style>@keyframes cf-on{from{opacity:0}}"
    + `@keyframes cf-off{0%{opacity:0}${percent(FILL)},${percent(SKETCH + FILL)}{opacity:1}to{opacity:0}}`
    + `@keyframes cf-glint{from{${from}}to{${to}}}`
    + (loop ? `@keyframes cf-shine{0%{${from};animation-timing-function:steps(${frames})}`
      + `${share(frames * FRAME)}{${to};animation-timing-function:step-end}${share(frames * FRAME + FRAME)},to{opacity:0}}` : "")
    + `.cf-p{animation:cf-on ${FRAME.toFixed(3)}s linear both}.cf-f{animation:cf-on ${FILL}s linear ${SKETCH}s both}`
    + (grid ? `.cf-g{animation:cf-on ${FILL}s linear both}` : `.cf-g{opacity:0;animation:cf-off ${built}s linear}`)
    + `.cf-s{opacity:0;animation:cf-glint ${crossing}s steps(${frames}) ${built}s`
    + (loop ? `,cf-shine ${LOOP}s linear ${shine.toFixed(2)}s infinite}` : "}")
    + sinking
    + "@media (prefers-reduced-motion:reduce){.cf-p,.cf-g,.cf-f,.cf-s{animation:none!important}}</style>"
    + `<g class="cf-g">${dotted}</g>${outline}<g class="cf-f">${paths(front)}</g>${sides}${glint}</svg>\n`;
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
function png({ pixels, background = null }, times = 1, margin = 0) {
  const cols = pixels[0].length * times + margin * 2;
  const rows = pixels.length * times + margin * 2;
  const raw = Buffer.alloc(rows * (cols * 4 + 1));
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      const colour = pixels[Math.floor((y - margin) / times)]?.[Math.floor((x - margin) / times)] ?? background;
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

/** Every file this script draws, by name. */
export function files() {
  const { mark, small, lockup, heroLight, heroDark, icon } = logo();
  return {
    "cadfun-mark.svg": svg(mark),
    "cadfun-mark-small.svg": svg(small),
    "cadfun-lockup.svg": svg(lockup),
    "cadfun-hero-light.svg": svg(heroLight),
    "cadfun-hero-dark.svg": svg(heroDark),
    "cadfun-mark-animated.svg": animated(mark),
    "cadfun-lockup-animated.svg": animated(lockup),
    "cadfun-hero-light-animated.svg": animated(heroLight, { loop: true }),
    "cadfun-hero-dark-animated.svg": animated(heroDark, { loop: true }),
    // The icons: the small mark for a browser's tab, and the mark on its ground for a home screen, which cuts the
    // corners itself. A size is a whole number of a drawing's pixels, and what is left over is margin.
    "favicon.svg": svg(small),
    "favicon-16.png": png(small),
    "favicon-32.png": png(small, 2),
    "favicon.ico": ico([[16, png(small)], [32, png(small, 2)], [48, png(small, 3)]]),
    "apple-touch-icon.png": png(icon, 5, 10),
    "icon-192.png": png(icon, 6),
    "icon-512.png": png(icon, 16),
  };
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const here = dirname(fileURLToPath(import.meta.url));
  const check = process.argv.includes("--check");
  const made = files();
  const stale = [];
  for (const [name, content] of Object.entries(made)) {
    const path = join(here, name);
    const bytes = Buffer.from(content);
    if (!check) writeFileSync(path, bytes);
    else if (!existsSync(path) || !readFileSync(path).equals(bytes)) stale.push(name);
  }
  // Everything here but the script and its README is drawn: a file no longer drawn is left over.
  const kept = new Set([...Object.keys(made), "generate.mjs", "README.md"]);
  const left = readdirSync(here).filter((name) => !kept.has(name));
  if (check && (stale.length || left.length)) {
    const again = "Run node apps/hosted/brand/generate.mjs.";
    if (stale.length) console.error(`Not what generate.mjs draws: ${stale.join(", ")}. ${again}`);
    if (left.length) console.error(`Not drawn by generate.mjs: ${left.join(", ")}. Delete them.`);
    process.exit(1);
  }
  console.log(check ? "Every file is what generate.mjs draws." : `Wrote the logo's files into ${here}`);
}
