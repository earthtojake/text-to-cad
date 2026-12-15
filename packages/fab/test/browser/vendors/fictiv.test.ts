import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { fictiv, isSignInPage } from "../../../src/browser/vendors/fictiv.js";

// Saved from the live site on 2026-12-14, signed out: what https://app.fictiv.com/ redirects to.
const login = readFileSync(new URL("../../fixtures/browser/fictiv/login.html", import.meta.url), "utf8");

test("recognises Fictiv's sign-in form", () => {
  expect(isSignInPage(login)).toBe(true);
});

test("does not take other pages for the sign-in form", () => {
  expect(isSignInPage("<body><h1>Your quotes</h1><button>Log in</button></body>")).toBe(false);
  expect(isSignInPage('<body><input type="password"><p>Change your password</p></body>')).toBe(false);
  expect(isSignInPage("")).toBe(false);
});

test("says what the terms say about automation", () => {
  expect(fictiv.note).toContain("https://www.fictiv.com/terms");
  expect(fictiv.note).toContain("without our prior written consent");
  expect(fictiv.loginUrl).toBe("https://app.fictiv.com/login");
});
