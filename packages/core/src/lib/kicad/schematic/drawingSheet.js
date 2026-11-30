/**
 * KiCad's default drawing sheet (its page frame and title block) as plot items, for one page: a port of the
 * engine's `cad.engine.formats.kicad.drawing_sheet`, all of it.
 *
 * KiCad prints every schematic page on a drawing sheet, by default the one built into KiCad (pl_editor's default,
 * `drawing_sheet_default_description.cpp`): the frame (two rectangles, at the 10 mm margin and 2 mm inside it,
 * with the column numbers along the top and bottom and the row letters down both sides every 50 mm, as many as the
 * page holds), every item of it flagged `frame`, and the title block in the bottom-right corner (its box, rows and
 * dividers, and its texts with their `${...}` substituted from the page's values). Positions are KiCad's: each from
 * a corner of the margin rectangle (the bottom-right unless the item names another), measured inward; a repeated
 * item steps inward and stops at the first that leaves the margin rectangle. A text that substitutes to nothing
 * draws nothing.
 *
 * Pure: the page's size and the variables in, plot items out.
 */
import { pyRound, strip } from "../builtins.js";
import { textStrokes } from "../../plot2d/strokeFont.js";

/** Every side's margin, mm. */
export const MARGIN = 10;
const TEXT_SIZE = 1.5;
const LINE_WIDTH = 0.15;
const TEXT_LINE_WIDTH = 0.15;

// [start, end, repeat, [incrx, incry]]: the frame's rectangles, and its lines [start, end, corner, repeat, incr].
const FRAME_RECTS = [[[0, 0, "lt"], [0, 0, "rb"], 2, [2, 2]]];
const FRAME_LINES = [
  [[50, 2], [50, 0], "lt", 30, [50, 0]], [[50, 2], [50, 0], "lb", 30, [50, 0]],
  [[0, 50], [2, 50], "lt", 30, [0, 50]], [[0, 50], [2, 50], "rt", 30, [0, 50]],
];
// [first label, position, corner, justify, repeat, incr]: the column numbers and row letters.
const FRAME_TEXTS = [
  ["1", [25, 1], "lt", "left", 100, [50, 0]], ["1", [25, 1], "lb", "left", 100, [50, 0]],
  ["A", [1, 25], "lt", "center", 100, [0, 50]], ["A", [1, 25], "rt", "center", 100, [0, 50]],
];
const FRAME_TEXT_SIZE = 1.3;
const TITLE_RECT = [[110, 34], [2, 2]];
const TITLE_LINES = [[[110, 5.5], [2, 5.5]], [[110, 8.5], [2, 8.5]], [[110, 12.5], [2, 12.5]], [[110, 18.5], [2, 18.5]],
  [[90, 8.5], [90, 5.5]], [[26, 8.5], [26, 2]]];
// [text, position from the bottom-right corner, size, bold, italic], each left-justified and centred on its row.
const TITLE_TEXTS = [
  ["Date: ${ISSUE_DATE}", [87, 6.9], TEXT_SIZE, false, false],
  ["${KICAD_VERSION}", [109, 4.1], TEXT_SIZE, false, false],
  ["Rev: ${REVISION}", [24, 6.9], TEXT_SIZE, true, false],
  ["Size: ${PAPER}", [109, 6.9], TEXT_SIZE, false, false],
  ["Id: ${#}/${##}", [24, 4.1], TEXT_SIZE, false, false],
  ["Title: ${TITLE}", [109, 10.7], 2.0, true, true],
  ["File: ${FILENAME}", [109, 14.3], TEXT_SIZE, false, false],
  ["Sheet: ${SHEETPATH}", [109, 17], TEXT_SIZE, false, false],
  ["${COMPANY}", [109, 20], TEXT_SIZE, true, false],
  ["${COMMENT1}", [109, 23], TEXT_SIZE, false, false],
  ["${COMMENT2}", [109, 26], TEXT_SIZE, false, false],
  ["${COMMENT3}", [109, 29], TEXT_SIZE, false, false],
  ["${COMMENT4}", [109, 32], TEXT_SIZE, false, false],
];
const VARIABLE = /\$\{([^}]*)\}/g;

const r = (value) => pyRound(value, 4) + 0;

/** `text` with each `${NAME}` that `values` (a Map) knows replaced; an unknown one stays as written. */
export function substitute(text, values) {
  return text.replace(VARIABLE, (whole, name) => (values.has(name) ? String(values.get(name)) : whole));
}

/**
 * KiCad's default drawing sheet on a `width` by `height` page (mm, y down), its variables from `values` (a Map:
 * `TITLE`, `ISSUE_DATE`, `REVISION`, `COMPANY`, `COMMENT1`.., `PAPER`, `FILENAME`, `SHEETPATH`, `KICAD_VERSION`,
 * `#`, `##`): the module doc.
 */
export function drawingSheetItems(width, height, values) {
  const left = MARGIN;
  const top = MARGIN;
  const right = width - MARGIN;
  const bottom = height - MARGIN;
  const place = ([x, y], corner) => [corner[0] === "l" ? left + x : right - x, corner[1] === "t" ? top + y : bottom - y];
  const inside = (point) => left - 1e-9 <= point[0] && point[0] <= right + 1e-9 && top - 1e-9 <= point[1] && point[1] <= bottom + 1e-9;
  const path = (points, flags = {}) => {
    const closed = points.length > 2 && points[0][0] === points.at(-1)[0] && points[0][1] === points.at(-1)[1];
    return { t: "path", pts: points.map(([x, y]) => [r(x), r(y)]), w: LINE_WIDTH, ...(closed ? { closed: true } : {}), ...flags };
  };
  const text = (content, at, size, justify, { bold = false, italic = false, flags = {} } = {}) => {
    if (!strip(content)) return null;
    const strokes = textStrokes(content, { size: [size, size], at, justify: justify !== "center" ? [justify] : [], italic, markup: true });
    if (!strokes.length) return null;
    return {
      t: "text", text: content, w: r(bold ? size / 5 : TEXT_LINE_WIDTH),
      strokes: strokes.map((stroke) => stroke.map(([x, y]) => [pyRound(x, 3) + 0, pyRound(y, 3) + 0])), ...flags,
    };
  };

  const items = [];
  for (const [[sx, sy, startCorner], [ex, ey, endCorner], repeat, [dx, dy]] of FRAME_RECTS) {
    for (let step = 0; step < repeat; step += 1) {
      const a = place([sx + dx * step, sy + dy * step], startCorner);
      const b = place([ex + dx * step, ey + dy * step], endCorner);
      if (step && !(inside(a) && a[0] < b[0] && a[1] < b[1])) break;
      items.push(path([a, [b[0], a[1]], b, [a[0], b[1]], a], { frame: true }));
    }
  }
  for (const [start, end, corner, repeat, [dx, dy]] of FRAME_LINES) {
    for (let step = 0; step < repeat; step += 1) {
      const a = place([start[0] + dx * step, start[1] + dy * step], corner);
      if (!inside(a)) break;
      items.push(path([a, place([end[0] + dx * step, end[1] + dy * step], corner)], { frame: true }));
    }
  }
  for (const [first, at, corner, justify, repeat, [dx, dy]] of FRAME_TEXTS) {
    for (let step = 0; step < repeat; step += 1) {
      const point = place([at[0] + dx * step, at[1] + dy * step], corner);
      if (!inside(point)) break;
      // KiCad's IncrementLabel: a digit counts on as a number, a letter as the letters after it.
      const label = /^[0-9]+$/.test(first) ? String(Number(first) + step) : String.fromCodePoint(first.codePointAt(0) + step);
      const item = text(label, point, FRAME_TEXT_SIZE, justify, { flags: { frame: true } });
      if (item) items.push(item);
    }
  }
  const [[sx, sy], [ex, ey]] = TITLE_RECT;
  const a = place([sx, sy], "rb");
  const b = place([ex, ey], "rb");
  items.push(path([a, [b[0], a[1]], b, [a[0], b[1]], a]));
  for (const [start, end] of TITLE_LINES) items.push(path([place(start, "rb"), place(end, "rb")]));
  for (const [content, at, size, bold, italic] of TITLE_TEXTS) {
    const item = text(substitute(content, values), place(at, "rb"), size, "left", { bold, italic });
    if (item) items.push(item);
  }
  return items;
}
