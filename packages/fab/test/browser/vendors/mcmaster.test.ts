import { readFile } from "node:fs/promises";
import { expect, test } from "vitest";
import { isPartNumber, mcmaster, pageFor, readLoginWall } from "../../../src/browser/vendors/mcmaster.js";

const fixture = (name: string) => readFile(new URL(`../../fixtures/browser/mcmaster/${name}.html`, import.meta.url), "utf8");

test("the page McMaster-Carr answers a part number with, signed out, is read as its log-in wall", async () => {
  expect(readLoginWall(await fixture("part"))).toBe("To continue browsing, please log in");
});

test("the page McMaster-Carr answers a keyword search with, signed out, is read as its log-in wall", async () => {
  expect(readLoginWall(await fixture("search"))).toBe("To continue browsing, please log in");
});

test("the log-in wall holds no price and no specification table", async () => {
  for (const name of ["part", "search"]) {
    const html = await fixture(name);
    expect(html).not.toMatch(/[$€£]\s*\d/);
    expect(html).not.toMatch(/Thread Size|per pack/i);
  }
});

test("other markup is not mistaken for the log-in wall", () => {
  expect(readLoginWall("")).toBeUndefined();
  expect(readLoginWall("<body><h1>Socket Head Screws</h1><p>To continue browsing, please log in</p></body>")).toBeUndefined();
  expect(readLoginWall('<body><form><input type="password"></form><p>Change your password</p></body>')).toBeUndefined();
});

test("a part number has its own page and anything else is a keyword search", () => {
  expect(isPartNumber("91290A115")).toBe(true);
  expect(isPartNumber(" 5234k57 ")).toBe(true);
  expect(isPartNumber("M3 socket head screw")).toBe(false);
  expect(isPartNumber("M3")).toBe(false);
  expect(isPartNumber("608")).toBe(false);
  expect(pageFor("91290a115")).toEqual({ kind: "part", url: "https://www.mcmaster.com/91290A115/" });
  expect(pageFor("M3 socket head screw")).toEqual({ kind: "search", url: "https://www.mcmaster.com/products/M3%20socket%20head%20screw/" });
});

test("the adapter offers a search only, and its note says what the terms say about robots", () => {
  expect(mcmaster.quote).toBeUndefined();
  expect(mcmaster.searchParts).toBeTypeOf("function");
  expect(mcmaster.note).toContain("https://www.mcmaster.com/termsandconditions");
  expect(mcmaster.note).toContain("use any robot, indexing agent or other automatic device");
  expect(mcmaster.note).toContain("not within those terms");
  expect(new URL(mcmaster.loginUrl).host).toBe("www.mcmaster.com");
});
