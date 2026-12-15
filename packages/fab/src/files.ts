import { readFile, stat } from "node:fs/promises";
import { basename, extname, resolve } from "node:path";
import type { FileFormat, PartFile } from "./vendor.js";

/** The caller asked for something that cannot be done as asked. */
export class InputError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "InputError";
  }
}

const FORMAT_BY_EXTENSION: Readonly<Record<string, FileFormat>> = {
  ".step": "step",
  ".stp": "step",
  ".stl": "stl",
  ".dxf": "dxf",
  ".3mf": "3mf",
  ".obj": "obj",
  ".iges": "iges",
  ".igs": "iges",
  ".dwg": "dwg",
  ".svg": "svg",
  ".ai": "ai",
  ".eps": "eps",
  ".zip": "zip",
};

export const DEFAULT_MAX_FILE_BYTES = 100 * 1024 * 1024;

export async function openPartFile(
  path: string,
  maxBytes: number = DEFAULT_MAX_FILE_BYTES,
): Promise<PartFile> {
  const absolute = resolve(path);
  const format = FORMAT_BY_EXTENSION[extname(absolute).toLowerCase()];
  if (!format) {
    const known = Object.keys(FORMAT_BY_EXTENSION).join(", ");
    throw new InputError(`${basename(absolute)} is not a supported file type. Supported: ${known}.`);
  }
  const info = await stat(absolute).catch(() => undefined);
  if (!info?.isFile()) throw new InputError(`No file at ${absolute}.`);
  if (info.size === 0) throw new InputError(`${absolute} is empty.`);
  if (info.size > maxBytes) {
    throw new InputError(`${absolute} is ${info.size} bytes, over the ${maxBytes} byte limit.`);
  }
  return {
    path: absolute,
    name: basename(absolute),
    format,
    sizeBytes: info.size,
    read: async () => new Uint8Array(await readFile(absolute)),
  };
}

export type Size3 = readonly [number, number, number];

function sizeOf(min: number[], max: number[]): Size3 | undefined {
  const size = [0, 1, 2].map((axis) => (max[axis] ?? NaN) - (min[axis] ?? NaN));
  const [x, y, z] = size;
  if (x === undefined || y === undefined || z === undefined) return undefined;
  return size.every(Number.isFinite) ? [x, y, z] : undefined;
}

/**
 * The bounding-box size of an STL, in the file's own units. STL carries no
 * unit, so the caller decides what the numbers mean. Returns `undefined` when
 * the bytes hold no triangles.
 */
export function stlBoundingSize(bytes: Uint8Array): Size3 | undefined {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  const grow = (axis: number, value: number) => {
    if (value < (min[axis] ?? Infinity)) min[axis] = value;
    if (value > (max[axis] ?? -Infinity)) max[axis] = value;
  };

  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const triangles = bytes.byteLength >= 84 ? view.getUint32(80, true) : 0;
  const isBinary = triangles > 0 && bytes.byteLength === 84 + triangles * 50;
  if (isBinary) {
    for (let t = 0; t < triangles; t++) {
      const firstVertex = 84 + t * 50 + 12;
      for (let v = 0; v < 3; v++) {
        for (let axis = 0; axis < 3; axis++) {
          grow(axis, view.getFloat32(firstVertex + v * 12 + axis * 4, true));
        }
      }
    }
    return sizeOf(min, max);
  }

  const text = new TextDecoder().decode(bytes);
  for (const match of text.matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/g)) {
    for (let axis = 0; axis < 3; axis++) grow(axis, Number(match[axis + 1]));
  }
  return sizeOf(min, max);
}

/** True when a part of `size` fits inside `limit` in some axis-aligned orientation. */
export function fitsWithin(size: Size3, limit: Size3): boolean {
  const descending = (values: Size3) => [...values].sort((a, b) => b - a);
  const part = descending(size);
  const envelope = descending(limit);
  return part.every((value, i) => value <= (envelope[i] ?? 0));
}
