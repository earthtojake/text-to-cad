import { expect, test } from "vitest";
import { fitsWithin, openPartFile, stlBoundingSize } from "../src/files.js";
import { stlOfSize, tempFile } from "./support/fakes.js";

test("recognises part files by extension, whatever the case", async () => {
  expect((await openPartFile(await tempFile("Part.STP"))).format).toBe("step");
  expect((await openPartFile(await tempFile("flat.dxf"))).format).toBe("dxf");
});

test("refuses empty and oversized files", async () => {
  await expect(openPartFile(await tempFile("empty.stl", ""))).rejects.toThrow(/empty/);
  await expect(openPartFile(await tempFile("big.stl", "x".repeat(20)), 10)).rejects.toThrow(/over the 10 byte limit/);
});

test("measures binary and ASCII STL", () => {
  expect(stlBoundingSize(stlOfSize(30, 20, 10))).toEqual([30, 20, 10]);
  const ascii = "solid a\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 2.5 0 0\nvertex 0 4e0 -1\nendloop\nendfacet\nendsolid a\n";
  expect(stlBoundingSize(new TextEncoder().encode(ascii))).toEqual([2.5, 4, 1]);
  expect(stlBoundingSize(new TextEncoder().encode("solid empty\nendsolid empty\n"))).toBeUndefined();
});

test("fits a part in whichever orientation works", () => {
  expect(fitsWithin([10, 300, 200], [300, 200, 10])).toBe(true);
  expect(fitsWithin([11, 300, 200], [300, 200, 10])).toBe(false);
});
