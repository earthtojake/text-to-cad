import { readFile } from "node:fs/promises";
import { expect, test } from "vitest";
import { protolabs, readSignInWall } from "../../../src/browser/vendors/protolabs.js";

const fixture = (name: string) => readFile(new URL(`../../fixtures/browser/protolabs/${name}.html`, import.meta.url), "utf8");

test("the page Protolabs sends a signed-out browser to is read as its account wall", async () => {
  expect(readSignInWall(await fixture("signup-wall"))).toEqual({ heading: "Create an account to get a quote", action: "Create Account" });
});

test("the account wall offers no upload and holds no price", async () => {
  const html = await fixture("signup-wall");
  expect(html).not.toMatch(/type="file"/);
  expect(html).not.toMatch(/[$€£]\s*\d/);
});

test("other markup is not mistaken for the account wall", () => {
  expect(readSignInWall('<div class="main"><h1>Your quote</h1><p>$120.00</p></div>')).toBeUndefined();
  expect(readSignInWall('<div class="main"><h1>Create an account to get a quote</h1></div>')).toBeUndefined();
  expect(readSignInWall("")).toBeUndefined();
});

test("the note tells the person what Protolabs' terms say about automation", () => {
  expect(protolabs.note).toContain("https://www.protolabs.com/legal-notices/");
  expect(protolabs.note).toContain("automated agents or scripts");
  expect(new URL(protolabs.loginUrl).host).toBe("buildit.protolabs.com");
});
