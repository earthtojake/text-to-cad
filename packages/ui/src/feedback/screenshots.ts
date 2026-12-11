import { createContext } from "react";
import { encodeBase64 } from "@cad/core/client";
import type { CadFeedbackScreenshot } from "@cad/core/client";

/** What a person may add, and how many: the API's limits. */
export const SCREENSHOT_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;
export const MAX_SCREENSHOTS = 3;
/**
 * All of a report's screenshots together, decoded, at most: 4 MiB, which as base64 (4/3) with the report's text at its
 * longest stays within what one request to the services can carry (a body of 5,933,440 bytes, from AWS's 6 MB:
 * `cad/_service/feedback.py`'s `MAX_BODY_BYTES`, the arithmetic beside it).
 */
export const SCREENSHOTS_MAX_BYTES = 4 * 1024 * 1024;
/** One screenshot's share of that: an even one, `SCREENSHOTS_MAX_BYTES / MAX_SCREENSHOTS`, so no screenshot is refused for what the others took. */
export const SCREENSHOT_SHARE_BYTES = Math.floor(SCREENSHOTS_MAX_BYTES / MAX_SCREENSHOTS);
/** The longest side a screenshot is sent at: a larger one is made smaller. */
export const SCREENSHOT_LONGEST_PX = 2560;
const JPEG_QUALITY = 0.9;
// How much smaller each try at a JPEG too large for its share is made, at least: its longest side by this, or by what
// its size says it needs (a JPEG's bytes go roughly with its pixels), whichever is smaller.
const STEP_DOWN = 0.85;

/** A screenshot as the dialog holds it: made afresh in the page (`remadeScreenshot`), ready to send. */
export interface Screenshot { type: "image/png" | "image/jpeg"; blob: Blob }

/** Why an image was not added: not an image the API takes, or one the page could not read or draw. */
export class ScreenshotRefused extends Error {
  constructor(readonly reason: "type" | "unreadable") { super(reason); this.name = "ScreenshotRefused"; }
}

/**
 * The picture of what the view on screen shows, where there is a view (`CadViewer` gives its renderer's `capture`,
 * the same picture a copy of the view makes): what a picture of the page puts where the view's canvas is
 * (`pageShot.ts`). Null where nothing can be pictured (the home, a file still loading, a view drawn out of sight).
 */
export const ViewCaptureContext = createContext<(() => Promise<Blob>) | null>(null);

/**
 * An image the person added, or the page's picture they took or marked, drawn again in the page and encoded afresh:
 * what its file said beside its pixels (where and when a photo was taken) is left behind, its longest side is at most
 * `SCREENSHOT_LONGEST_PX`, and it fits its share of a report (`SCREENSHOT_SHARE_BYTES`): a PNG where one fits, else a
 * JPEG (what was clear made white), else the same JPEG smaller, its longest side stepped down until it fits. Never
 * refused for its size; refused (`ScreenshotRefused`) only where it is no image the API takes or cannot be read or
 * drawn.
 */
export async function remadeScreenshot(source: Blob): Promise<Screenshot> {
  if (!(SCREENSHOT_TYPES as readonly string[]).includes(source.type)) throw new ScreenshotRefused("type");
  let bitmap: ImageBitmap;
  try { bitmap = await createImageBitmap(source); } catch { throw new ScreenshotRefused("unreadable"); }
  try {
    const longest = Math.max(bitmap.width, bitmap.height, 1);
    const encode = async (type: Screenshot["type"], scale: number) => {
      const width = Math.max(1, Math.round(bitmap.width * scale)), height = Math.max(1, Math.round(bitmap.height * scale));
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const context = canvas.getContext("2d");
      if (!context) throw new ScreenshotRefused("unreadable");
      // A JPEG has no transparency: what was clear is white, not black.
      if (type === "image/jpeg") { context.fillStyle = "#ffffff"; context.fillRect(0, 0, width, height); }
      context.drawImage(bitmap, 0, 0, width, height);
      const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, type, JPEG_QUALITY));
      if (!blob) throw new ScreenshotRefused("unreadable");
      return { type, blob, width, height };
    };
    let scale = Math.min(1, SCREENSHOT_LONGEST_PX / longest);
    if (source.type === "image/png") {
      const png = await encode("image/png", scale);
      if (png.blob.size <= SCREENSHOT_SHARE_BYTES) return { type: png.type, blob: png.blob };
    }
    for (;;) {
      const jpeg = await encode("image/jpeg", scale);
      // At one pixel a JPEG is some hundreds of bytes: the steps end long before.
      if (jpeg.blob.size <= SCREENSHOT_SHARE_BYTES || (jpeg.width === 1 && jpeg.height === 1)) return { type: jpeg.type, blob: jpeg.blob };
      scale *= Math.min(STEP_DOWN, Math.sqrt(SCREENSHOT_SHARE_BYTES / jpeg.blob.size));
    }
  } finally {
    bitmap.close();
  }
}

/** A screenshot as a report carries it: its type and its bytes in standard base64, with no `data:` prefix. */
export async function screenshotData(shot: Screenshot): Promise<CadFeedbackScreenshot> {
  return { type: shot.type, data: encodeBase64(new Uint8Array(await shot.blob.arrayBuffer())) };
}
