/** The command line as an agent drives it: arguments in, JSON out. */
import { expect, test } from "vitest";
import { runCli, USAGE, VERSION } from "../src/cli.js";
import { byHand, catalog, cutter, tempFile } from "./support/fakes.js";

const vendors = [cutter, byHand, catalog];
const now = () => new Date("2026-03-01T00:00:00.000Z");

async function fab(args: string[], env: Record<string, string> = { CUTTER_KEY: "k" }) {
  const result = await runCli(args, { vendors, env, now });
  return { ...result, data: result.stdout && result.code === 0 && args[0] !== "--help" && args[0] !== "--version" ? JSON.parse(result.stdout) : undefined };
}

test("lists vendors, and can filter them", async () => {
  const { data } = await fab(["vendors"]);
  expect(data.vendors.map((v: { id: string }) => v.id)).toEqual(["cutter", "by-hand", "catalog"]);
  expect((await fab(["vendors", "--supports", "quote"])).data.vendors.map((v: { id: string }) => v.id)).toEqual(["cutter"]);
  expect((await fab(["vendors", "--process", "catalog-parts"])).data.vendors.map((v: { id: string }) => v.id)).toEqual(["catalog"]);
});

test("quotes a part end to end: real price from the API vendor, link from the manual one", async () => {
  const { data } = await fab(["quote", await tempFile("bracket.dxf"), "--quantity", "3"]);
  expect(data.quantity).toBe(3);
  expect(data.results).toEqual([
    expect.objectContaining({ kind: "quote", vendor: "cutter", total: 37.5, currency: "USD", source: "vendor-api" }),
    expect.objectContaining({ kind: "handoff", vendor: "by-hand" }),
  ]);
});

test("asks only the vendors named, with the material given", async () => {
  const file = await tempFile("bracket.dxf");
  const { data } = await fab(["quote", file, "-n", "2", "--vendors", "cutter", "--material", "Unobtainium"]);
  expect(data.results).toEqual([expect.objectContaining({ kind: "error", vendor: "cutter", code: "unsupported" })]);
});

test("a vendor without its credentials is a result, not a failure of the command", async () => {
  const { code, data } = await fab(["quote", await tempFile("bracket.dxf"), "--vendors", "cutter"], {});
  expect(code).toBe(0);
  expect(data.results).toEqual([expect.objectContaining({ kind: "not-configured", missingEnv: ["CUTTER_KEY"] })]);
});

test("serves capabilities with their source, and a limits check", async () => {
  expect((await fab(["capabilities", "cutter"])).data).toMatchObject({
    live: false,
    capabilities: { materials: ["6061 Aluminum", "Mild Steel"], source: "https://cutter.example.test/specs", retrieved: "2026-01-01" },
  });
  const check = await fab(["check", await tempFile("a.step"), "--vendor", "cutter", "--size", "500,10,10"]);
  expect(check.data).toMatchObject({ basis: "published-limits", verdict: "issues-found" });
});

test("searches catalogs and looks up an order", async () => {
  const search = await fab(["search", "M3", "screw", "--limit", "3"], { CATALOG_KEY: "k" });
  expect(search.data.results).toEqual([expect.objectContaining({ vendor: "catalog" })]);
  expect((await fab(["status", "cutter", "O-1"])).data).toMatchObject({ kind: "status", vendor: "cutter", orderId: "O-1", status: "In production" });
});

test.each([
  [["capabilities", "nope"], 'fab: No vendor "nope". Known vendors: cutter, by-hand, catalog.\n'],
  [["quote", "/nonexistent.step"], "fab: No file at /nonexistent.step.\n"],
  [["quote", "a.step", "--quantity", "0"], "fab: --quantity must be a whole number from 1.\n"],
  [["quote", "a.step", "--process", "knitting"], expect.stringContaining("--process must be one of: ")],
  [["quote", "a.step", "--colour", "red"], expect.stringContaining("--colour")],
  [["check", "a.step"], "fab: fab check needs --vendor <id>. See fab vendors.\n"],
  [["check", "a.step", "--vendor", "cutter", "--size", "10,20"], expect.stringContaining("--size takes three positive numbers")],
  [["search"], "fab: fab search needs keywords or a part number.\n"],
  [["status", "cutter"], "fab: fab status takes <vendor> <order-id>. See fab --help.\n"],
  [["frobnicate"], 'fab: No command "frobnicate". See fab --help.\n'],
])("reports a caller's mistake on stderr with exit code 2: %j", async (args, message) => {
  const result = await fab(args as string[]);
  expect(result).toMatchObject({ code: 2, stderr: message });
  expect(result.stdout).toBeUndefined();
});

test("has no command that orders or pays", async () => {
  for (const command of ["order", "place-order", "place_order", "buy", "pay", "checkout"]) {
    const result = await fab([command, "cutter", "Q-1"], { CUTTER_KEY: "k" });
    expect(result).toMatchObject({ code: 2, stderr: expect.stringContaining("No command") });
  }
  expect(USAGE).toContain("quote-only");
  expect(USAGE).not.toMatch(/\bfab (order|buy|pay)\b/);
});

test("prints its usage and its version", async () => {
  expect(await fab(["--help"])).toMatchObject({ code: 0, stdout: USAGE });
  expect(await fab([])).toMatchObject({ code: 2, stderr: USAGE });
  expect(await fab(["--version"])).toMatchObject({ code: 0, stdout: `${VERSION}\n` });
});
