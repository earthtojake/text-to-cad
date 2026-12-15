import { readFile } from "node:fs/promises";
import { expect, test } from "vitest";
import { readEmailWall, xometry } from "../../../src/browser/vendors/xometry.js";

const fixture = (vendor: string, name: string) => readFile(new URL(`../../fixtures/browser/${vendor}/${name}.html`, import.meta.url), "utf8");

test("the dialog Xometry opens after an upload is read as its email prompt", async () => {
  expect(readEmailWall(await fixture("xometry", "email-wall"))).toEqual({
    heading: "Enter Your Email",
    message: "To keep your uploaded files secure and access your quote, please enter your email address.",
    fileName: "mirror_left.step",
  });
});

test("the email prompt holds no price", async () => {
  expect(await fixture("xometry", "email-wall")).not.toMatch(/[$€£]\s*\d/);
});

test("other markup is not mistaken for the email prompt", () => {
  expect(readEmailWall("<dialog class=\"modal\"><h3>Your Quote</h3><p>$41.20</p></dialog>")).toBeUndefined();
  expect(readEmailWall("<dialog class=\"modal\"><h3>Enter Your Email</h3></dialog>")).toBeUndefined();
  expect(readEmailWall("")).toBeUndefined();
});

test("the note tells the person what Xometry's agreement says about automation", () => {
  expect(xometry.note).toContain("https://www.xometry.com/service-agreement/");
  expect(xometry.note).toContain("7.1.2");
  expect(xometry.note).toContain("spiders, robots, scrapers, crawlers");
  expect(new URL(xometry.loginUrl).host).toBe("www.xometry.com");
});
