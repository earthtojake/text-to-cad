import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent as ReactPointerEvent } from "react";
import { Undo2 } from "lucide-react";

import { Button } from "../primitives/button.jsx";
import { DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../primitives/dialog.jsx";
import { SegmentedControl } from "../primitives/segmented-control.jsx";
import { Spinner } from "../primitives/spinner.js";
import { useI18n } from "../i18n/index.js";

/**
 * Marking up a screenshot before it is sent, inside the feedback dialog: a box round what matters, a line drawn by
 * hand, a crop, each undone in turn, then Done (the marks drawn into the picture: `flattenScreenshot`) or Cancel. One
 * colour, a red that reads on the viewer's light and dark alike. A finger draws as a mouse does. From the keyboard:
 * the tools, Undo (⌘/Ctrl+Z), Done and Cancel are buttons; on the picture, with Box or Crop, Enter adds one in the
 * middle, the arrows move the last one and Shift with them resizes it.
 */

/** The marks' colour, drawn into the picture sent. */
export const INK = "#ff1f1f";
export type Rect = { x: number; y: number; width: number; height: number };
export type Mark = { kind: "box"; rect: Rect } | { kind: "pen"; points: [number, number][] };
export type Tool = "box" | "pen" | "crop";
interface Drawing { marks: readonly Mark[]; crop: Rect | null }

/** A mark's line, in the picture's own pixels: thicker on a larger picture, so it reads the same once scaled down. */
export function inkWidth(width: number, height: number) {
  return Math.max(2, Math.round(Math.max(width, height) / 320));
}

/** A rectangle from two corners, inside the picture. */
function between(ax: number, ay: number, bx: number, by: number, width: number, height: number): Rect {
  const x0 = Math.max(0, Math.min(ax, bx)), y0 = Math.max(0, Math.min(ay, by));
  const x1 = Math.min(width, Math.max(ax, bx)), y1 = Math.min(height, Math.max(ay, by));
  return { x: x0, y: y0, width: Math.max(0, x1 - x0), height: Math.max(0, y1 - y0) };
}

/** Draws the marks on `context`, in the picture's pixels shifted by `offset` (a crop's corner) and scaled by `scale`. */
export function drawMarks(context: CanvasRenderingContext2D, marks: readonly Mark[], line: number, scale = 1, offset = { x: 0, y: 0 }) {
  context.save();
  context.strokeStyle = INK;
  context.lineWidth = line * scale;
  context.lineJoin = "round";
  context.lineCap = "round";
  for (const mark of marks) {
    context.beginPath();
    if (mark.kind === "box") {
      context.strokeRect((mark.rect.x - offset.x) * scale, (mark.rect.y - offset.y) * scale, mark.rect.width * scale, mark.rect.height * scale);
      continue;
    }
    mark.points.forEach(([x, y], index) => (index ? context.lineTo : context.moveTo).call(context, (x - offset.x) * scale, (y - offset.y) * scale));
    if (mark.points.length === 1) context.lineTo((mark.points[0][0] - offset.x) * scale + 0.01, (mark.points[0][1] - offset.y) * scale);
    context.stroke();
  }
  context.restore();
}

/**
 * The picture as it is sent: cropped (where there is a crop), the marks drawn into it, a PNG. `image`: anything a canvas
 * draws, `width` by `height` pixels.
 */
export async function flattenScreenshot(image: CanvasImageSource, width: number, height: number, { marks, crop }: Drawing): Promise<Blob> {
  const area = crop && crop.width >= 1 && crop.height >= 1 ? crop : { x: 0, y: 0, width, height };
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(area.width);
  canvas.height = Math.round(area.height);
  const context = canvas.getContext("2d");
  if (!context) throw new Error("The picture could not be drawn");
  context.drawImage(image, area.x, area.y, area.width, area.height, 0, 0, canvas.width, canvas.height);
  drawMarks(context, marks, inkWidth(width, height), 1, area);
  const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("The picture could not be drawn");
  return blob;
}

// How far an arrow moves or resizes the last box or the crop: a 50th of the picture's side.
const STEP = 1 / 50;

export function ScreenshotEditor({ image, onDone, onCancel }: { image: Blob; onDone(edited: Blob): void; onCancel(): void }) {
  const { t } = useI18n();
  const [bitmap, setBitmap] = useState<ImageBitmap | null>(null);
  const [failed, setFailed] = useState(false);
  const [tool, setTool] = useState<Tool>("box");
  const [drawing, setDrawing] = useState<Drawing>({ marks: [], crop: null });
  const [history, setHistory] = useState<readonly Drawing[]>([]);
  const [busy, setBusy] = useState(false);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const frame = useRef<HTMLDivElement | null>(null);
  const canvas = useRef<HTMLCanvasElement | null>(null);
  // The mark being drawn, before it is one of the drawing's.
  const live = useRef<{ start: [number, number]; mark: Mark | null; crop: Rect | null } | null>(null);
  const [, redraw] = useState(0);

  useEffect(() => {
    let made: ImageBitmap | null = null, gone = false;
    createImageBitmap(image).then(bitmap => { made = bitmap; if (gone) bitmap.close(); else setBitmap(bitmap); }, () => { if (!gone) setFailed(true); });
    return () => { gone = true; made?.close(); };
  }, [image]);
  // The picture fits the dialog's width, and the window's height less the dialog's words and buttons round it (at most
  // 60% of it), so Done is never pushed out of sight on a phone.
  useLayoutEffect(() => {
    const box = frame.current;
    if (!box || !bitmap) return undefined;
    const fit = () => {
      const high = box.ownerDocument.defaultView?.innerHeight ?? 800;
      const room = box.clientWidth, tall = Math.max(160, Math.min(high * 0.6, high - 380));
      const scale = Math.min(1, room / bitmap.width, tall / bitmap.height);
      setSize({ width: Math.max(1, Math.floor(bitmap.width * scale)), height: Math.max(1, Math.floor(bitmap.height * scale)) });
    };
    fit();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(fit);
    observer.observe(box);
    return () => observer.disconnect();
  }, [bitmap]);

  const width = bitmap?.width ?? 1, height = bitmap?.height ?? 1;
  const scale = size.width / width;
  // Paints the picture, the marks, the one being drawn and the crop (what is cut away dimmed).
  useEffect(() => {
    const target = canvas.current;
    if (!target || !bitmap || !size.width) return;
    const ratio = target.ownerDocument.defaultView?.devicePixelRatio || 1;
    target.width = Math.round(size.width * ratio);
    target.height = Math.round(size.height * ratio);
    const context = target.getContext("2d");
    if (!context) return;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.drawImage(bitmap, 0, 0, size.width, size.height);
    const marks = live.current?.mark ? [...drawing.marks, live.current.mark] : drawing.marks;
    drawMarks(context, marks, inkWidth(width, height), scale);
    const crop = live.current?.crop ?? drawing.crop;
    if (crop) {
      context.save();
      context.fillStyle = "rgba(0, 0, 0, 0.55)";
      context.beginPath();
      context.rect(0, 0, size.width, size.height);
      context.rect(crop.x * scale, crop.y * scale, crop.width * scale, crop.height * scale);
      context.fill("evenodd");
      context.setLineDash([6, 4]);
      context.strokeStyle = "#ffffff";
      context.lineWidth = 1.5;
      context.strokeRect(crop.x * scale, crop.y * scale, crop.width * scale, crop.height * scale);
      context.restore();
    }
  });

  const change = useCallback((next: Drawing) => {
    setHistory(held => [...held, drawing]);
    setDrawing(next);
  }, [drawing]);
  const undo = () => {
    if (!history.length) return;
    setDrawing(history[history.length - 1]);
    setHistory(held => held.slice(0, -1));
  };

  // Where a pointer is, in the picture's pixels.
  const at = (event: ReactPointerEvent<HTMLCanvasElement>): [number, number] => {
    const box = event.currentTarget.getBoundingClientRect();
    return [Math.min(width, Math.max(0, (event.clientX - box.left) / scale)), Math.min(height, Math.max(0, (event.clientY - box.top) / scale))];
  };
  const down = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    if (event.button !== 0 || !bitmap) return;
    event.preventDefault();
    try { event.currentTarget.setPointerCapture?.(event.pointerId); } catch { /* a pointer already gone */ }
    const point = at(event);
    live.current = { start: point, mark: tool === "pen" ? { kind: "pen", points: [point] } : null, crop: null };
    redraw(count => count + 1);
  };
  const move = (event: ReactPointerEvent<HTMLCanvasElement>) => {
    const held = live.current;
    if (!held) return;
    const [x, y] = at(event);
    if (tool === "pen" && held.mark?.kind === "pen") held.mark.points.push([x, y]);
    else if (tool === "box") held.mark = { kind: "box", rect: between(held.start[0], held.start[1], x, y, width, height) };
    else held.crop = between(held.start[0], held.start[1], x, y, width, height);
    redraw(count => count + 1);
  };
  const up = () => {
    const held = live.current;
    live.current = null;
    if (!held) return;
    // Too small to mean anything (a tap): nothing is added, but a pen's dot.
    const tiny = (rect: Rect) => rect.width * scale < 4 || rect.height * scale < 4;
    if (held.mark?.kind === "pen") change({ ...drawing, marks: [...drawing.marks, held.mark] });
    else if (held.mark?.kind === "box" && !tiny(held.mark.rect)) change({ ...drawing, marks: [...drawing.marks, held.mark] });
    else if (held.crop && !tiny(held.crop)) change({ ...drawing, crop: held.crop });
    else redraw(count => count + 1);
  };

  // The keyboard's way to a box or a crop: Enter adds one in the middle; the arrows move the last, Shift resizes it.
  const keys = (event: KeyboardEvent<HTMLCanvasElement>) => {
    if (tool === "pen" || !bitmap) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      const rect = tool === "box" ? { x: width / 3, y: height / 3, width: width / 3, height: height / 3 }
        : { x: width / 10, y: height / 10, width: width * 0.8, height: height * 0.8 };
      change(tool === "box" ? { ...drawing, marks: [...drawing.marks, { kind: "box", rect }] } : { ...drawing, crop: rect });
      return;
    }
    const arrow = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!arrow) return;
    let index = -1;
    drawing.marks.forEach((mark, at) => { if (mark.kind === "box") index = at; });
    const box = index >= 0 ? drawing.marks[index] : null;
    const last = tool === "crop" ? drawing.crop : box?.kind === "box" ? box.rect : null;
    if (!last) return;
    event.preventDefault();
    const dx = arrow[0] * width * STEP, dy = arrow[1] * height * STEP;
    const moved = event.shiftKey
      ? between(last.x, last.y, last.x + Math.max(width * STEP, last.width + dx), last.y + Math.max(height * STEP, last.height + dy), width, height)
      : { ...last, x: Math.min(width - last.width, Math.max(0, last.x + dx)), y: Math.min(height - last.height, Math.max(0, last.y + dy)) };
    if (tool === "crop") { change({ ...drawing, crop: moved }); return; }
    change({ ...drawing, marks: drawing.marks.map((mark, at) => (at === index ? { kind: "box", rect: moved } : mark)) });
  };
  const done = async () => {
    if (!bitmap || busy) return;
    if (!drawing.marks.length && !drawing.crop) { onCancel(); return; }
    setBusy(true);
    try { onDone(await flattenScreenshot(bitmap, width, height, drawing)); } catch { setBusy(false); setFailed(true); }
  };

  return <div className="flex min-h-0 flex-col gap-4 p-6" data-screenshot-editor=""
    onKeyDown={event => {
      if ((event.metaKey || event.ctrlKey) && !event.shiftKey && event.key.toLowerCase() === "z") { event.preventDefault(); undo(); }
    }}>
    <DialogHeader>
      <DialogTitle>{t("feedback.editor.title")}</DialogTitle>
      <DialogDescription>{t("feedback.editor.description")}</DialogDescription>
    </DialogHeader>
    <div className="flex flex-wrap items-center gap-2">
      <SegmentedControl value={tool} label={t("feedback.editor.tool")} onChange={value => setTool(value as Tool)}
        options={(["box", "pen", "crop"] as const).map(value => ({ value, label: t(`feedback.editor.${value}`) }))} />
      <Button type="button" variant="ghost" size="control" disabled={!history.length || busy} onClick={undo} aria-keyshortcuts="Control+Z Meta+Z" data-editor-undo="">
        <Undo2 aria-hidden="true" />{t("feedback.editor.undo")}
      </Button>
    </div>
    <div ref={frame} className="grid min-h-40 w-full place-items-center overflow-hidden rounded-md bg-muted" data-editor-frame="">
      {failed ? <p role="alert" className="p-4 text-xs text-destructive">{t("feedback.editor.failed")}</p>
        : !bitmap ? <Spinner className="text-muted-foreground" />
        : <canvas ref={canvas} tabIndex={0} role="img" aria-label={t(tool === "pen" ? "feedback.editor.canvasPen" : "feedback.editor.canvas")}
          style={{ width: size.width, height: size.height }} className="touch-none cursor-crosshair outline-none focus-visible:ring-2 focus-visible:ring-ring"
          onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={keys} data-editor-canvas="" />}
    </div>
    <DialogFooter>
      <Button type="button" variant="ghost" size="sm" onClick={onCancel} data-editor-cancel="">{t("feedback.cancel")}</Button>
      <Button type="button" size="sm" disabled={!bitmap || busy} onClick={() => { void done(); }} data-editor-done="">{t("feedback.editor.done")}</Button>
    </DialogFooter>
  </div>;
}
