#!/usr/bin/env node
// cad.fun's logo: the block letters of text-to-cad's own logo (apps/docs/public/brand/logo-cad.svg), the same
// drawing in the product's brand blue. C, A and D are the letters of models/branding/src/profiles.json; the dot, F,
// U and N are drawn here to the same rules. Each letter is its front outline, pushed back along one vector: a face
// for every edge that looks up or to the right, a dark line round each face and a light one inside the upper ones,
// and a soft shadow under the whole. It is written beside this file as SVG, PNG and ICO: the mark (the C alone), a
// mark for small sizes, the word, the word building itself and then moving for as long as it is shown, and the
// icons (README.md says what each file is).
//
//   node apps/hosted/site/brand/generate.mjs           # writes every file again, the same bytes each run
//   node apps/hosted/site/brand/generate.mjs --check   # fails where a file here is not what this draws, or is not drawn
//
// Node alone: no dependency, no network.

import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { deflateSync } from "node:zlib";

const here = dirname(fileURLToPath(import.meta.url));
const PROFILES = JSON.parse(readFileSync(join(here, "../../../../models/branding/src/profiles.json"), "utf8"));

// The view: a depth of 2 shows 0.84 to the right and 0.84 up, and a letter has 0.36 of room round it.
const SLANT = 0.42;
const DEPTH = [PROFILES.depth * SLANT, -PROFILES.depth * SLANT];
const GAP = PROFILES.gap;
const HEIGHT = PROFILES.height;
const ROOM = 0.36;
const EDGE = 0.038; // the dark line round a face
const LIGHT = { width: 0.037, shift: 0.042, top: 0.6, front: 0.38 }; // the light line inside an upper or a front face
const SHADOW = { blur: 0.075, dx: 0.035, dy: 0.1, colour: "#0a244c", opacity: 0.22 };
// A face's gradient runs between two points of its letter's own box.
const RUNS = { front: [0, 0, 2, 4], top: [0, -1, 3, 4], side: [0, 0, 4, 3] };

// The brand blue (packages/ui/src/styles/palette.css, `--brand`) for C, A and D, and its lighter blue (`--brand-text`
// on the dark theme) for the dot and F, U and N. `edge` is the line round a face, `light` the line inside one.
const BLUE = {
  name: "blue", front: ["#43a0fd", "#3b8cf0", "#2f75cf"], top: ["#96cdff", "#579ff1"], side: ["#377cd5", "#204a91"],
  edge: "#16345d", light: "#d3e9ff", sketch: "#3b8cf0", flat: { front: "#3b8cf0", top: "#96cdff", side: "#285fad" },
};
const LIGHTER = {
  name: "lighter", front: ["#b6dcff", "#6aaeff"], top: ["#eaf6ff", "#b6dcff"], side: ["#67b0ff", "#4384dd"],
  edge: "#24416a", light: "#ffffff", sketch: "#6aaeff", flat: { front: "#6aaeff", top: "#b6dcff", side: "#4384dd" },
};
// The ground of an icon that must fill its square: the viewer's dark background.
const GROUND = "#282b33";

// The dot, F, U and N, to the letters' rules: 3 wide and 4 high, strokes of 1 or 1.5, corners cut by 0.5, every
// point on the half unit, the outline clockwise from the top left. The F is the profiles' E without its foot, the U
// their A upside down without its bar, and the dot one unit square on the baseline.
const OWN = {
  ".": [[[0, 3], [1, 3], [1, 4], [0, 4], [0, 3]]],
  F: [[[0, 0], [3, 0], [3, 1], [1.5, 1], [1.5, 1.5], [3, 1.5], [3, 2.5], [1.5, 2.5], [1.5, 4], [0, 4], [0, 0]]],
  U: [[[0, 0], [1, 0], [1, 2.5], [2, 2.5], [2, 0], [3, 0], [3, 3.5], [2.5, 4], [0.5, 4], [0, 3.5], [0, 0]]],
  N: [[[0, 0], [1, 0], [2, 2], [2, 0], [3, 0], [3, 4], [2, 4], [1, 2], [1, 4], [0, 4], [0, 0]]],
};
const WORD = [["C", BLUE], ["A", BLUE], ["D", BLUE], [".", LIGHTER], ["F", LIGHTER], ["U", LIGHTER], ["N", LIGHTER]];

const add = ([x, y], [dx, dy]) => [x + dx, y + dy];
const num = (value) => String(+value.toFixed(4));
const point = ([x, y]) => `${num(x)},${num(y)}`;
const path = (loops) => loops.map((loop) => `M${loop.map(point).join("L")}Z`).join("");
// Twice a loop's area: above zero where it runs clockwise on a page, whose y runs down.
const turn = (loop) => loop.reduce((sum, [x, y], at) => {
  const [nx, ny] = loop[(at + 1) % loop.length];
  return sum + x * ny - nx * y;
}, 0);

/** A letter: its outline as closed loops, the outline's corners, its edges (a straight run each) and its width. */
function letter(name) {
  const loops = OWN[name] ?? PROFILES.letters[name];
  loops.forEach((loop, at) => {
    if (turn(loop) > 0 !== (at === 0)) throw new Error(`${name}: an outline runs clockwise, a hole the other way`);
  });
  const corners = loops.map((closed) => {
    const loop = closed.slice(0, -1);
    return loop.filter((corner, at) => {
      const before = loop[(at - 1 + loop.length) % loop.length];
      const after = loop[(at + 1) % loop.length];
      return Math.abs((corner[0] - before[0]) * (after[1] - corner[1]) - (corner[1] - before[1]) * (after[0] - corner[0])) > 1e-9;
    });
  });
  const edges = corners.flatMap((loop) => loop.map((corner, at) => [corner, loop[(at + 1) % loop.length]]));
  return { name, loops, corners, edges, width: Math.max(...loops[0].map(([x]) => x)) };
}

/**
 * The faces an edge's push back shows, from the furthest to the nearest: an edge looks out along its normal, and is
 * seen where that is with the depth. `flat` keeps the edges seen end on as well, which a lean of the depth shows.
 * A face that looks up more than right is a top, lit; any other a side.
 */
function faces({ edges }, { flat = false } = {}) {
  return edges.map(([a, b]) => {
    const normal = [b[1] - a[1], a[0] - b[0]];
    const seen = normal[0] * DEPTH[0] + normal[1] * DEPTH[1];
    const middle = (a[0] + b[0] - a[1] - b[1]) / 2;
    return { a, b, seen, middle, kind: -normal[1] > normal[0] ? "top" : "side" };
  }).filter(({ seen }) => seen > (flat ? -1e-9 : 1e-9))
    .map((face, at) => ({ ...face, at }))
    .sort((one, other) => (one.seen > 1e-9) - (other.seen > 1e-9) || one.middle - other.middle || one.at - other.at);
}
const quad = ({ a, b }, depth = DEPTH) => [a, add(a, depth), add(b, depth), b];

/** A row of letters: each with its place along x and its colours, and the row's width. */
function row(letters) {
  let x = 0;
  const placed = letters.map(([name, colours]) => {
    const drawn = { ...letter(name), x, colours };
    x += drawn.width + GAP;
    return drawn;
  });
  return { letters: placed, width: x - GAP };
}
/** The box of a row with its room: as wide as it needs, or the square its height makes, the row in its middle. */
function boxOf({ width }, { square = false, room = ROOM } = {}) {
  const h = HEIGHT + DEPTH[0] + room * 2;
  const w = square ? h : width + DEPTH[0] + room * 2;
  return [(width + DEPTH[0] - w) / 2, (HEIGHT + DEPTH[1] - h) / 2, w, h];
}
const boxText = (box) => box.map(num).join(" ");

// ---------------------------------------------------------------------------------------------------------------
// SVG.

const stops = (colours) => colours.map((colour, at) => (
  `<stop${at ? ` offset="${at === colours.length - 1 ? "1" : ".5"}"` : ""} stop-color="${colour}"/>`)).join("");
function gradients(id, palettes) {
  return palettes.map((colours) => Object.entries(RUNS).map(([face, [x1, y1, x2, y2]]) => (
    `<linearGradient id="${id}-${colours.name}-${face}" gradientUnits="userSpaceOnUse" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}">`
    + `${stops(colours[face])}</linearGradient>`)).join("")).join("");
}
const shadow = (id) => (
  `<filter id="${id}-shadow" x="-30%" y="-40%" width="170%" height="200%" color-interpolation-filters="sRGB">`
  + `<feGaussianBlur in="SourceAlpha" stdDeviation="${num(SHADOW.blur)}"/><feOffset dx="${num(SHADOW.dx)}" dy="${num(SHADOW.dy)}" result="shadow"/>`
  + `<feFlood flood-color="${SHADOW.colour}" flood-opacity="${num(SHADOW.opacity)}"/><feComposite in2="shadow" operator="in"/></filter>`);
const palettesOf = (letters) => [...new Set(letters.map(({ colours }) => colours))];
const edged = (colours) => `stroke="${colours.edge}" stroke-width="${num(EDGE)}" stroke-linejoin="round"`;
const lit = (colours, opacity) => (
  `fill="none" stroke="${colours.light}" stroke-opacity="${num(opacity)}" stroke-width="${num(LIGHT.width)}" `
  + `transform="translate(${num(LIGHT.shift)} ${num(LIGHT.shift)})"`);
const open = (box, label, more = "") => (
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${boxText(box)}" role="img" aria-label="${label}"${more}><title>${label}</title>`);

/** A still drawing of a row of letters, its ids starting with `id`. */
function still(drawn, { id, label, square = false }) {
  const clips = [];
  const lighted = (d, colours, opacity) => {
    clips.push(`<clipPath id="${id}-light-${clips.length}"><path d="${d}" clip-rule="evenodd"/></clipPath>`);
    return `<g clip-path="url(#${id}-light-${clips.length - 1})"><path d="${d}" ${lit(colours, opacity)}/></g>`;
  };
  const art = drawn.letters.map((one) => {
    const { colours } = one;
    const sides = faces(one).map((face) => {
      const d = path([quad(face)]);
      return `<path ${edged(colours)} fill="url(#${id}-${colours.name}-${face.kind})" d="${d}"/>`
        + (face.kind === "top" ? lighted(d, colours, LIGHT.top) : "");
    }).join("");
    const front = path(one.loops);
    return `<g transform="translate(${num(one.x)} 0)">${sides}`
      + `<path ${edged(colours)} fill="url(#${id}-${colours.name}-front)" fill-rule="evenodd" d="${front}"/>`
      + `${lighted(front, colours, LIGHT.front)}</g>`;
  }).join("");
  return `${open(boxOf(drawn, { square }), label)}<defs>${gradients(id, palettesOf(drawn.letters))}${shadow(id)}`
    + `${clips.join("")}</defs><use href="#${id}-art" filter="url(#${id}-shadow)"/><g id="${id}-art">${art}</g></svg>\n`;
}

/** The mark for 16 and 32 pixels: the C with each face one colour and no lines, filling its square. */
function small(drawn, { label }) {
  const art = drawn.letters.map((one) => {
    const { flat } = one.colours;
    return `<g transform="translate(${num(one.x)} 0)">`
      + faces(one).map((face) => `<path fill="${flat[face.kind]}" d="${path([quad(face)])}"/>`).join("")
      + `<path fill="${flat.front}" fill-rule="evenodd" d="${path(one.loops)}"/></g>`;
  }).join("");
  return `${open(boxOf(drawn, { square: true, room: SMALL_ROOM }), label)}${art}</svg>\n`;
}
const SMALL_ROOM = 0.1;

// The word building itself, in seconds: the sketch's grid, each letter's outline drawn round and filled, the next
// 0.08 s behind, then each pushed back from its front face. After it the depth leans to one side and the other for
// as long as the drawing is shown, a whole lean every 8 seconds.
const BUILD = { all: 2.7, grid: 0.3, sketch: 0.25, draw: 0.6, push: 1.35, pushed: 0.5, next: 0.08 };
const SWAY = { period: 8, lean: [0.15, 0.15] };

/** The word building itself and then moving (SMIL): what it ends as, and comes back to, is the still drawing. */
function animated(drawn, { id, label }) {
  const box = boxOf(drawn);
  const [left, top, width, height] = box;
  const dur = `dur="${num(BUILD.all)}s" fill="freeze"`;
  const times = (...seconds) => seconds.map((second) => num(Math.min(1, second / BUILD.all))).join(";");
  const linear = (count) => `calcMode="spline" keySplines="${Array(count).fill("0 0 1 1").join(";")}"`;
  const defs = [];
  const clips = [];
  let count = 0;
  const lighted = (shape, line) => {
    clips.push(`<clipPath id="${id}-light-${clips.length}">${shape}</clipPath>`);
    return `<g clip-path="url(#${id}-light-${clips.length - 1})">${line}</g>`;
  };
  // A lean and back, eased as a sine is.
  const eased = "0.39 0.575 0.565 1;0.47 0 0.745 0.715;0.39 0.575 0.565 1;0.47 0 0.745 0.715";
  const art = drawn.letters.map((one, nth) => {
    const { colours } = one;
    const push = BUILD.push + nth * BUILD.next;
    const sides = faces(one, { flat: true }).map((face) => {
      const name = `${id}-f${count++}`;
      const full = path([quad(face)]);
      const flat = path([quad(face, [0, 0])]);
      const leaning = [1, -1].map((way) => path([quad(face, add(DEPTH, SWAY.lean.map((lean) => lean * way)))]));
      defs.push(`<path id="${name}" data-face="${[...face.a, ...face.b].map(num).join(" ")}" d="${full}">`
        + `<animate attributeName="d" ${dur} keyTimes="${times(0, push, push + BUILD.pushed, BUILD.all)}" `
        + `values="${flat};${flat};${full};${full}" calcMode="spline" keySplines="0 0 1 1;0.5 0 0.25 1;0 0 1 1"/>`
        + `<animate attributeName="d" begin="${num(BUILD.all)}s" dur="${num(SWAY.period)}s" repeatCount="indefinite" `
        + `keyTimes="0;.25;.5;.75;1" values="${full};${leaning[0]};${full};${leaning[1]};${full}" calcMode="spline" keySplines="${eased}"/></path>`);
      const use = `<use href="#${name}"`;
      return `${use} ${edged(colours)} fill="url(#${id}-${colours.name}-${face.kind})"/>`
        + (face.kind === "top" && face.seen > 1e-9 ? lighted(`${use}/>`, `${use} ${lit(colours, LIGHT.top)}/>`) : "");
    }).join("");
    const front = path(one.loops);
    return `<g transform="translate(${num(one.x)} 0)">`
      + `<animate attributeName="opacity" ${dur} keyTimes="${times(0, push, push + 0.08, push + BUILD.pushed, push + BUILD.pushed + 0.15, BUILD.all)}" `
      + `values="0;0;0.55;0.55;1;1" ${linear(5)}/>${sides}`
      + `<path ${edged(colours)} fill="url(#${id}-${colours.name}-front)" fill-rule="evenodd" d="${front}"/>`
      + `${lighted(`<path d="${front}" clip-rule="evenodd"/>`, `<path d="${front}" ${lit(colours, LIGHT.front)}/>`)}</g>`;
  }).join("");
  // The sketch over it: each letter's outline drawn round, then filled, and gone as the letter stands.
  const sketch = drawn.letters.map((one, nth) => {
    const start = BUILD.sketch + nth * BUILD.next;
    const end = BUILD.push + nth * BUILD.next + BUILD.pushed;
    const front = path(one.loops);
    const round = num(one.loops.reduce((sum, loop) => sum + loop.slice(1).reduce((length, [x, y], at) => (
      length + Math.hypot(x - loop[at][0], y - loop[at][1])), 0), 0) + 0.1);
    return `<g transform="translate(${num(one.x)} 0)" opacity="0">`
      + `<animate attributeName="opacity" ${dur} keyTimes="${times(0, start, start + 0.01, end, end + 0.2, BUILD.all)}" values="0;0;1;1;0;0" ${linear(5)}/>`
      + `<path d="${front}" fill="${one.colours.sketch}" fill-rule="evenodd" fill-opacity="0">`
      + `<animate attributeName="fill-opacity" ${dur} keyTimes="${times(0, start + BUILD.draw - 0.1, start + BUILD.draw + 0.1, BUILD.all)}" values="0;0;0.22;0.22" ${linear(3)}/></path>`
      + `<path d="${front}" fill="none" stroke="${one.colours.sketch}" stroke-width="0.05" stroke-linejoin="round" stroke-dasharray="${round}" stroke-dashoffset="0">`
      + `<animate attributeName="stroke-dashoffset" ${dur} keyTimes="${times(0, start, start + BUILD.draw, BUILD.all)}" values="${round};${round};0;0" ${linear(3)}/></path></g>`;
  }).join("");
  // The grid the sketch is on: a line every unit and a fainter one between, the baseline and the cap line dashed.
  const right = left + width;
  const bottom = top + height;
  const lines = (from, step) => {
    const d = [];
    for (let x = Math.ceil((left - from) / step) * step + from; x <= right; x += step) d.push(`M${num(x)},${num(top)}V${num(bottom)}`);
    for (let y = Math.ceil((top - from) / step) * step + from; y <= bottom; y += step) d.push(`M${num(left)},${num(y)}H${num(right)}`);
    return d.join("");
  };
  const ruled = (opacity) => `stroke="${BLUE.sketch}" stroke-opacity="${opacity}" stroke-width="1" vector-effect="non-scaling-stroke"`;
  const guide = (y) => `<line x1="${num(left)}" y1="${y}" x2="${num(right)}" y2="${y}" stroke="${BLUE.sketch}" stroke-width=".03" stroke-dasharray=".2 .12" stroke-opacity=".7">`
    + `<animate attributeName="x2" ${dur} keyTimes="${times(0, 0.05, 0.6, BUILD.all)}" values="${num(left)};${num(left)};${num(right)};${num(right)}" calcMode="spline" keySplines="0 0 1 1;0.6 0 0.4 1;0 0 1 1"/></line>`;
  const grid = `<g opacity="0" mask="url(#${id}-grid)">`
    + `<animate attributeName="opacity" ${dur} keyTimes="${times(0, BUILD.grid, BUILD.all - 0.45, BUILD.all - 0.05, BUILD.all)}" values="0;1;1;0;0" ${linear(4)}/>`
    + `<path d="${lines(0.5, 1)}" ${ruled(".12")}/><path d="${lines(0, 1)}" ${ruled(".24")}/>${guide(0)}${guide(HEIGHT)}</g>`;
  const vignette = `<radialGradient id="${id}-vignette" cx=".5" cy=".5" r=".5"><stop offset=".6" stop-color="#fff"/><stop offset="1" stop-color="#000"/></radialGradient>`
    + `<mask id="${id}-grid" maskContentUnits="userSpaceOnUse"><rect x="${num(left)}" y="${num(top)}" width="${num(width)}" height="${num(height)}" fill="url(#${id}-vignette)"/></mask>`;
  const moves = ` data-depth="${DEPTH.map(num).join(" ")}" data-built="${num(BUILD.all)}" data-sway="${[SWAY.period, ...SWAY.lean].map(num).join(" ")}"`;
  return `${open(box, label, moves)}<defs>${gradients(id, palettesOf(drawn.letters))}${shadow(id)}${vignette}`
    + `${defs.join("")}${clips.join("")}</defs>${grid}<use href="#${id}-art" filter="url(#${id}-shadow)"/>`
    + `<g id="${id}-art">${art}</g>${sketch}</svg>\n`;
}

// ---------------------------------------------------------------------------------------------------------------
// PNG and ICO: the same drawing, painted here.

const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
function inside(loops, x, y) {
  let odd = false;
  for (const loop of loops) {
    for (let at = 0; at < loop.length; at++) {
      const [ax, ay] = loop[at];
      const [bx, by] = loop[(at + 1) % loop.length];
      if (ay > y !== by > y && x < ax + ((y - ay) / (by - ay)) * (bx - ax)) odd = !odd;
    }
  }
  return odd;
}
function near(loops, x, y, reach) {
  for (const loop of loops) {
    for (let at = 0; at < loop.length; at++) {
      const [ax, ay] = loop[at];
      const [bx, by] = loop[(at + 1) % loop.length];
      const [dx, dy] = [bx - ax, by - ay];
      const along = dx || dy ? Math.min(1, Math.max(0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy))) : 0;
      if (Math.hypot(x - ax - along * dx, y - ay - along * dy) <= reach) return true;
    }
  }
  return false;
}
const boundsOf = (loops, reach) => {
  const xs = loops.flat().map(([x]) => x);
  const ys = loops.flat().map(([, y]) => y);
  return [Math.min(...xs) - reach, Math.min(...ys) - reach, Math.max(...xs) + reach, Math.max(...ys) + reach];
};
/** A fill's colour at a point: a flat one, or a gradient's between its two points. */
function painter(colours, run) {
  const all = colours.map(rgb);
  if (all.length === 1) return () => all[0];
  const [x1, y1, x2, y2] = run;
  const length = (x2 - x1) ** 2 + (y2 - y1) ** 2;
  return (x, y) => {
    const along = Math.min(1, Math.max(0, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / length)) * (all.length - 1);
    const from = Math.min(all.length - 2, Math.floor(along));
    return all[from].map((value, at) => value + (all[from + 1][at] - value) * (along - from));
  };
}
/** What a still drawing paints, in its order: fills and lines, each in its letter's own box. */
function paints(drawn, { flat = false } = {}) {
  return drawn.letters.flatMap((one) => {
    const { colours } = one;
    const fill = (loops, kind) => ({
      x: one.x, loops, bounds: boundsOf(loops, 0),
      colour: flat ? painter([colours.flat[kind]]) : painter(colours[kind], RUNS[kind]),
    });
    const line = (loops, colour, width, { opacity = 1, shift = 0, clip = null } = {}) => {
      const moved = loops.map((loop) => loop.map((corner) => add(corner, [shift, shift])));
      return { x: one.x, loops: moved, reach: width / 2, opacity, clip, bounds: boundsOf(moved, width / 2), colour: painter([colour]) };
    };
    const front = one.corners;
    const sides = faces(one).flatMap((face) => {
      const loops = [quad(face)];
      if (flat) return [fill(loops, face.kind)];
      return [fill(loops, face.kind), line(loops, colours.edge, EDGE), ...(face.kind === "top"
        ? [line(loops, colours.light, LIGHT.width, { opacity: LIGHT.top, shift: LIGHT.shift, clip: loops })] : [])];
    });
    if (flat) return [...sides, fill(front, "front")];
    return [...sides, fill(front, "front"), line(front, colours.edge, EDGE),
      line(front, colours.light, LIGHT.width, { opacity: LIGHT.front, shift: LIGHT.shift, clip: front })];
  });
}
/**
 * A drawing's box painted `size` pixels a side: [red, green, blue, alpha] a pixel, each 0 to 1 and the colours not
 * yet multiplied by alpha, every pixel the mean of `fine` by `fine` points of it.
 */
function painted(ops, [left, top, side], size, { fine, shade = true, ground = null }) {
  const pixels = new Float64Array(size * size * 4); // colour times alpha, and alpha
  const scale = side / size;
  for (let py = 0; py < size; py++) {
    for (let px = 0; px < size; px++) {
      const sum = [0, 0, 0, 0];
      const [x0, y0] = [left + px * scale, top + py * scale];
      const here = ops.filter(({ x, bounds }) => (
        x0 + scale >= x + bounds[0] && y0 + scale >= bounds[1] && x0 <= x + bounds[2] && y0 <= bounds[3]));
      for (let sy = 0; sy < fine && here.length; sy++) {
        for (let sx = 0; sx < fine; sx++) {
          const x = left + (px + (sx + 0.5) / fine) * scale;
          const y = top + (py + (sy + 0.5) / fine) * scale;
          let [r, g, b, a] = [0, 0, 0, 0]; // the colour times its alpha
          for (const op of here) {
            const [lx, ly] = [x - op.x, y];
            if (lx < op.bounds[0] || ly < op.bounds[1] || lx > op.bounds[2] || ly > op.bounds[3]) continue;
            if (op.reach === undefined ? !inside(op.loops, lx, ly) : !near(op.loops, lx, ly, op.reach)) continue;
            if (op.clip && !inside(op.clip, lx, ly)) continue;
            const colour = op.colour(lx, ly);
            const over = op.opacity ?? 1;
            r = colour[0] * over + r * (1 - over);
            g = colour[1] * over + g * (1 - over);
            b = colour[2] * over + b * (1 - over);
            a = over + a * (1 - over);
          }
          sum[0] += r; sum[1] += g; sum[2] += b; sum[3] += a;
        }
      }
      pixels.set(sum.map((value) => value / (fine * fine)), (py * size + px) * 4);
    }
  }
  // The shadow: the drawing's own shape, blurred, moved and tinted, under it.
  const under = new Float64Array(size * size);
  if (shade) {
    const sigma = SHADOW.blur / scale;
    const radius = Math.ceil(sigma * 3);
    const weights = Array.from({ length: radius * 2 + 1 }, (_, at) => Math.exp(-((at - radius) ** 2) / (2 * sigma * sigma)));
    const total = weights.reduce((sum, weight) => sum + weight, 0);
    const blur = (from, step) => {
      const to = new Float64Array(size * size);
      for (let y = 0; y < size; y++) {
        for (let x = 0; x < size; x++) {
          let sum = 0;
          for (let at = -radius; at <= radius; at++) {
            const [nx, ny] = [x + at * step[0], y + at * step[1]];
            if (nx >= 0 && ny >= 0 && nx < size && ny < size) sum += from[ny * size + nx] * weights[at + radius];
          }
          to[y * size + x] = sum / total;
        }
      }
      return to;
    };
    const alpha = Float64Array.from({ length: size * size }, (_, at) => pixels[at * 4 + 3]);
    const soft = blur(blur(alpha, [1, 0]), [0, 1]);
    const at = (x, y) => (x >= 0 && y >= 0 && x < size && y < size ? soft[y * size + x] : 0);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const [fx, fy] = [x - SHADOW.dx / scale, y - SHADOW.dy / scale];
        const [x0, y0] = [Math.floor(fx), Math.floor(fy)];
        const [tx, ty] = [fx - x0, fy - y0];
        under[y * size + x] = SHADOW.opacity * ((at(x0, y0) * (1 - tx) + at(x0 + 1, y0) * tx) * (1 - ty)
          + (at(x0, y0 + 1) * (1 - tx) + at(x0 + 1, y0 + 1) * tx) * ty);
      }
    }
  }
  const dark = rgb(SHADOW.colour);
  const floor = ground ? rgb(ground) : null;
  const out = Buffer.alloc(size * size * 4);
  for (let at = 0; at < size * size; at++) {
    const a = pixels[at * 4 + 3];
    let alpha = a + under[at] * (1 - a);
    let colour = [0, 1, 2].map((channel) => pixels[at * 4 + channel] + dark[channel] * under[at] * (1 - a));
    if (floor) {
      colour = colour.map((value, channel) => value + floor[channel] * (1 - alpha));
      alpha = 1;
    }
    out.set([...colour.map((value) => (alpha ? Math.round(value / alpha) : 0)), Math.round(alpha * 255)], at * 4);
  }
  return out;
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
/** A square PNG of `size` pixels a side, from its pixels' bytes. */
function png(bytes, size) {
  const raw = Buffer.alloc(size * (size * 4 + 1));
  for (let y = 0; y < size; y++) bytes.copy(raw, y * (size * 4 + 1) + 1, y * size * 4, (y + 1) * size * 4);
  const chunk = (type, data) => {
    const body = Buffer.concat([Buffer.from(type), data]);
    const sized = Buffer.alloc(body.length + 8);
    sized.writeUInt32BE(data.length, 0);
    body.copy(sized, 4);
    sized.writeUInt32BE(crc(body), body.length + 4);
    return sized;
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(size, 0);
  header.writeUInt32BE(size, 4);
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

/** A still drawing of letters in colours of the caller's: what this draws, to set beside another drawing of it. */
export function relief(letters, options) {
  return still(row(letters), options);
}

/** Every file this script draws, by name. */
export function files() {
  const c = row([WORD[0]]);
  const word = row(WORD);
  // A browser's tab takes the small mark, a point of it 8 by 8 to a pixel; a home screen the mark on its ground,
  // two thirds of the square, which the screen cuts the corners of itself.
  const tab = (size) => png(painted(paints(c, { flat: true }), boxOf(c, { square: true, room: SMALL_ROOM }), size, { fine: 8, shade: false }), size);
  const home = (size) => {
    const [left, top, side] = boxOf(c, { square: true });
    const wide = side * 1.3;
    return png(painted(paints(c), [left - (wide - side) / 2, top - (wide - side) / 2, wide], size, { fine: 4, ground: GROUND }), size);
  };
  const tabs = [16, 32, 48].map(tab);
  return {
    "cadfun-mark.svg": still(c, { id: "cadfun-mark", label: "cad.fun", square: true }),
    "cadfun-mark-small.svg": small(c, { label: "cad.fun" }),
    "cadfun-word.svg": still(word, { id: "cadfun-word", label: "cad.fun" }),
    "cadfun-word-animated.svg": animated(word, { id: "cadfun-build", label: "cad.fun" }),
    "favicon.svg": small(c, { label: "cad.fun" }),
    "favicon-16.png": tabs[0],
    "favicon-32.png": tabs[1],
    "favicon.ico": ico([16, 32, 48].map((size, at) => [size, tabs[at]])),
    "apple-touch-icon.png": home(180),
    "icon-192.png": home(192),
    "icon-512.png": home(512),
  };
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const check = process.argv.includes("--check");
  const made = files();
  const stale = [];
  for (const [name, content] of Object.entries(made)) {
    const file = join(here, name);
    const bytes = Buffer.from(content);
    if (!check) writeFileSync(file, bytes);
    else if (!existsSync(file) || !readFileSync(file).equals(bytes)) stale.push(name);
  }
  // Everything here but the script and its README is drawn: a file no longer drawn is left over.
  const kept = new Set([...Object.keys(made), "generate.mjs", "README.md"]);
  const left = readdirSync(here).filter((name) => !kept.has(name));
  if (check && (stale.length || left.length)) {
    const again = "Run node apps/hosted/site/brand/generate.mjs.";
    if (stale.length) console.error(`Not what generate.mjs draws: ${stale.join(", ")}. ${again}`);
    if (left.length) console.error(`Not drawn by generate.mjs: ${left.join(", ")}. Delete them.`);
    process.exit(1);
  }
  console.log(check ? "Every file is what generate.mjs draws." : `Wrote the logo's files into ${here}`);
}
