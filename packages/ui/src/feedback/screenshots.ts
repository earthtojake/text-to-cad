import { createContext } from "react";
import { encodeBase64 } from "@cad/core/client";
import type { CadFeedbackScreenshot } from "@cad/core/client";

/** What a person may add, and how many: the API's limits. */
export const SCREENSHOT_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;
export const MAX_SCREENSHOTS = 3;
export const SCREENSHOT_MAX_BYTES = 5 * 1024 * 1024;
/** The longest side a screenshot is sent at: a larger one is made smaller. */
export const SCREENSHOT_LONGEST_PX = 2560;
const JPEG_QUALITY = 0.9;

/** A screenshot as the dialog holds it: made afresh in the page (`remadeScreenshot`), ready to send. */
export interface Screenshot { type: "image/png" | "image/jpeg"; blob: Blob }

/** Why an image was not added: not an image the API takes, one the page could not read, or one too large. */
export class ScreenshotRefused extends Error {
  constructor(readonly reason: "type" | "unreadable" | "large") { super(reason); this.name = "ScreenshotRefused"; }
}

/**
 * The picture of what the view on screen shows, where there is a view (`CadViewer` gives its renderer's `capture`,
 * the same picture a copy of the view makes): what a picture of the page puts where the view's canvas is
 * (`pageShot.ts`). Null where nothing can be pictured (the home, a file still loading, a view drawn out of sight).
 */
export const ViewCaptureContext = createContext<(() => Promise<Blob>) | null>(null);

/**
 * An image the person added, drawn again in the page and encoded afresh: what its file said beside its pixels (where
 * and when a photo was taken) is left behind, and its longest side is at most `SCREENSHOT_LONGEST_PX`. A PNG stays a
 * PNG, unless that is past `SCREENSHOT_MAX_BYTES`; anything else, and such a PNG, is a JPEG. Refused
 * (`ScreenshotRefused`) where it is no image the API takes, cannot be read, or is still too large.
 */
export async function remadeScreenshot(source: Blob): Promise<Screenshot> {
  if (!(SCREENSHOT_TYPES as readonly string[]).includes(source.type)) throw new ScreenshotRefused("type");
  let bitmap: ImageBitmap;
  try { bitmap = await createImageBitmap(source); } catch { throw new ScreenshotRefused("unreadable"); }
  try {
    const scale = Math.min(1, SCREENSHOT_LONGEST_PX / Math.max(bitmap.width, bitmap.height, 1));
    const width = Math.max(1, Math.round(bitmap.width * scale)), height = Math.max(1, Math.round(bitmap.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) throw new ScreenshotRefused("unreadable");
    const encode = async (type: Screenshot["type"]) => {
      context.clearRect(0, 0, width, height);
      // A JPEG has no transparency: what was clear is white, not black.
      if (type === "image/jpeg") { context.fillStyle = "#ffffff"; context.fillRect(0, 0, width, height); }
      context.drawImage(bitmap, 0, 0, width, height);
      const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, type, JPEG_QUALITY));
      if (!blob) throw new ScreenshotRefused("unreadable");
      return { type, blob };
    };
    let shot = await encode(source.type === "image/png" ? "image/png" : "image/jpeg");
    if (shot.blob.size > SCREENSHOT_MAX_BYTES && shot.type === "image/png") shot = await encode("image/jpeg");
    if (shot.blob.size > SCREENSHOT_MAX_BYTES) throw new ScreenshotRefused("large");
    return shot;
  } finally {
    bitmap.close();
  }
}

/** A screenshot as a report carries it: its type and its bytes in standard base64, with no `data:` prefix. */
export async function screenshotData(shot: Screenshot): Promise<CadFeedbackScreenshot> {
  return { type: shot.type, data: encodeBase64(new Uint8Array(await shot.blob.arrayBuffer())) };
}
