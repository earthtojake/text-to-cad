import { env } from "cloudflare:workers";
import { afterEach, describe, expect, it, vi } from "vitest";

import { sha256, stamp } from "../src/auth/secrets";
import { address, api, Browser, mail, mailedCode, ORIGIN } from "./browser";


afterEach(() => {
  vi.restoreAllMocks();
});

/** Answers GitHub's and Google's endpoints by `answers` (a URL's start, its answer) and records what was asked. */
function providers(answers: [string, (request: Request) => Response | Promise<Response>][]) {
  const asked: Request[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const request = new Request(input, init);
    asked.push(request.clone());
    const found = answers.find(([start]) => request.url.startsWith(start));
    if (!found) throw new Error(`no network in tests: ${request.url}`);
    return found[1](request);
  });
  return asked;
}

function github(user: { id: number; login: string; name: string | null }, emails: unknown) {
  return providers([
    ["https://github.com/login/oauth/access_token", () => Response.json({ access_token: "gho_test", token_type: "bearer" })],
    ["https://api.github.com/user/emails", () => Response.json(emails)],
    ["https://api.github.com/user", () => Response.json(user)],
  ]);
}

function idToken(claims: Record<string, unknown>): string {
  const part = (value: unknown) => btoa(JSON.stringify(value)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
  return `${part({ alg: "RS256", typ: "JWT" })}.${part(claims)}.c2lnbmF0dXJl`;
}

/** A browser showing the sign-in page, where its forms are posted from. */
async function atSignin(): Promise<Browser> {
  const browser = new Browser();
  expect((await browser.fetch("/signin")).status).toBe(200);
  return browser;
}

/** Starts a sign-in with `provider` in `browser`, and answers its callback as the provider would: the answer. */
async function roundTrip(browser: Browser, provider: "github" | "google", next = "/account") {
  const start = await browser.fetch(`/signin/${provider}?next=${encodeURIComponent(next)}`);
  expect(start.status).toBe(302);
  const to = new URL(start.headers.get("Location")!);
  return { to, back: (query: Record<string, string>) =>
    browser.fetch(`/signin/${provider}/callback?${new URLSearchParams(query)}`) };
}

describe("signing in with an email code", () => {
  it("mails a 6-digit code and trades it for a session, which signs the browser in", async () => {
    const email = address();
    const browser = await atSignin();
    const sent = await browser.post("/signin/email", { email: email.toUpperCase(), next: "/device?code=BCDF-GHJK" });
    expect(sent.status).toBe(200);
    expect(await sent.text()).toContain(email);
    const text = await mail(email);
    expect(text).toMatch(new RegExp(`as ${email.replace(/[.+]/g, "\\$&")} is \\d{6}\\.`));
    const code = await mailedCode(email);
    // Nothing of the code is kept but its digest, nor of the browser's secret, in a cookie only under /signin/email.
    const kept = await env.DB.prepare("SELECT * FROM email_codes WHERE key = ?1").bind(await sha256(email)).first();
    expect(kept).toMatchObject({ hash: await sha256(`${email}:${code}`), tries: 0 });
    expect(JSON.stringify(kept)).not.toContain(code);
    const bound = sent.headers.getSetCookie().find((line) => line.startsWith("cad_email="))!;
    expect(bound).toMatch(/^cad_email=[A-Za-z0-9_-]{43}; Path=\/signin\/email; HttpOnly; Secure; SameSite=Lax; Max-Age=600$/);
    expect(kept!.browser).toBe(await sha256(browser.cookies.get("cad_email")!));

    const wrong = await browser.post("/signin/email/verify", { email, code: code === "000000" ? "111111" : "000000" });
    expect(wrong.status).toBe(400);
    expect(browser.cookies.has("cad_session")).toBe(false);
    const signed = await browser.post("/signin/email/verify", { email, code: `${code.slice(0, 3)} ${code.slice(3)}`,
      next: "/device?code=BCDF-GHJK" });
    expect(signed.status).toBe(302);
    expect(signed.headers.get("Location")).toBe("/device?code=BCDF-GHJK");
    const cookie = signed.headers.getSetCookie().find((line) => line.startsWith("cad_session="))!;
    expect(cookie).toMatch(/HttpOnly/);
    expect(cookie).toMatch(/Secure/);
    expect(cookie).toMatch(/SameSite=Lax/);
    expect(cookie).toMatch(/Max-Age=2592000/);
    // The code is used: its row and its cookie go.
    expect(browser.cookies.has("cad_email")).toBe(false);
    expect(await env.DB.prepare("SELECT count(*) AS n FROM email_codes WHERE key = ?1").bind(await sha256(email)).first("n"))
      .toBe(0);

    const account = await (await browser.fetch("/v1/account")).json<Record<string, unknown>>();
    expect(account).toMatchObject({ email, name: "", identities: ["email"], plan: "free",
      limits: { builder_seconds: 18000, warm_builders: 1, idle_seconds: 90, build_seconds: 300,
        stored_bytes: 1073741824, build_bytes: 268435456 },
      usage: { builder_seconds: 0, stored_bytes: 0 } });
    expect(account.id).toMatch(/^[A-Za-z0-9_][A-Za-z0-9_-]{21}$/);
    // The session is kept as its digest alone.
    const token = browser.cookies.get("cad_session")!;
    expect(await env.DB.prepare("SELECT count(*) AS n FROM sessions WHERE hash = ?").bind(await sha256(token)).first("n")).toBe(1);
    // A code works once.
    const again = await (await atSignin()).post("/signin/email/verify", { email, code });
    expect(again.status).toBe(400);
  });

  it("gives a code 5 tries and 10 minutes", async () => {
    const email = address();
    const browser = await atSignin();
    await browser.post("/signin/email", { email });
    const code = await mailedCode(email);
    const other = code === "123456" ? "654321" : "123456";
    for (let tried = 1; tried < 5; tried += 1) {
      expect((await browser.post("/signin/email/verify", { email, code: other })).status).toBe(400);
    }
    const last = await browser.post("/signin/email/verify", { email, code: other });
    expect(await last.text()).toContain("Too many wrong codes");
    expect((await browser.post("/signin/email/verify", { email, code })).status).toBe(400);
    expect(browser.cookies.has("cad_session")).toBe(false);

    await browser.post("/signin/email", { email });
    const late = await mailedCode(email);
    await env.DB.prepare("UPDATE email_codes SET expires = ?1 WHERE key = ?2").bind(stamp(Date.now() - 1000), await sha256(email)).run();
    const expired = await browser.post("/signin/email/verify", { email, code: late });
    expect(expired.status).toBe(400);
    expect(await expired.text()).toContain("expired");
  });

  it("counts a try before it compares one: wrong guesses at once, each from another client, end the code", async () => {
    const email = address();
    const browser = await atSignin();
    expect((await browser.post("/signin/email", { email })).status).toBe(200);
    const code = await mailedCode(email);
    const wrong = (n: number) => String((Number(code) + 1 + n) % 1_000_000).padStart(6, "0");
    const guess = (from: number, count: number) => Promise.all(Array.from({ length: count }, async (_, n) =>
      (await atSignin()).post("/signin/email/verify", { email, code: wrong(from + n) })));
    // 24 at once, within the address's 25 tries an hour: 5 take a try (and, from other browsers, are refused), and
    // the code is dead.
    const guesses = await guess(0, 24);
    expect(guesses.map((answer) => answer.status).every((status) => status === 400)).toBe(true);
    const texts = await Promise.all(guesses.map((answer) => answer.text()));
    expect(texts.filter((text) => text.includes("Enter the code in the browser you asked for it in"))).toHaveLength(5);
    expect(texts.filter((text) => text.includes("Too many wrong codes"))).toHaveLength(19);
    const right = await browser.post("/signin/email/verify", { email, code });
    expect(right.status).toBe(400);
    expect(await right.text()).toContain("Too many wrong codes");
    expect(browser.cookies.has("cad_session")).toBe(false);
    // 36 more at once, then the right code again: past the address's tries, nothing is compared.
    const more = await guess(24, 36);
    expect(more.map((answer) => answer.status).every((status) => status === 400 || status === 429)).toBe(true);
    const again = await browser.post("/signin/email/verify", { email, code });
    expect(again.status).toBe(429);
    expect(browser.cookies.has("cad_session")).toBe(false);
  });

  it("mails an address at most 5 codes an hour, however many clients ask at once", async () => {
    const email = address();
    const answers = await Promise.all(Array.from({ length: 30 }, async () =>
      (await atSignin()).post("/signin/email", { email })));
    expect(answers.filter((answer) => answer.status === 200)).toHaveLength(5);
    expect(answers.filter((answer) => answer.status === 429)).toHaveLength(25);
  });

  it("makes one session of a right code entered twice at once", async () => {
    const email = address();
    const browser = await atSignin();
    await browser.post("/signin/email", { email });
    const code = await mailedCode(email);
    const answers = await Promise.all([1, 2].map(() => browser.post("/signin/email/verify", { email, code })));
    expect(answers.map((answer) => answer.status).sort()).toEqual([302, 400]);
    const account = await env.DB.prepare("SELECT account FROM identities WHERE identity = ?1").bind(`email:${email}`)
      .first<string>("account");
    expect(await env.DB.prepare("SELECT count(*) AS n FROM sessions WHERE account = ?1").bind(account).first("n")).toBe(1);
  });

  it("takes a code only in the browser that asked for it, saying so", async () => {
    const email = address();
    const laptop = await atSignin();
    const asked = await laptop.post("/signin/email", { email });
    expect(await asked.text()).toContain("only in this browser");
    const code = await mailedCode(email);
    const phone = await atSignin();
    const elsewhere = await phone.post("/signin/email/verify", { email, code });
    expect(elsewhere.status).toBe(400);
    expect(await elsewhere.text()).toContain("Enter the code in the browser you asked for it in, or ask for a new one here.");
    expect(phone.cookies.has("cad_session")).toBe(false);
    // The browser that asked still signs in with it.
    expect((await laptop.post("/signin/email/verify", { email, code })).status).toBe(302);
  });

  it("takes both forms only from the service's own page", async () => {
    const email = address();
    for (const origin of ["https://elsewhere.example", "https://mcp.cad.fun", null]) {
      const refused = await (await atSignin()).post("/signin/email", { email }, { origin });
      expect(refused.status, String(origin)).toBe(403);
      expect(refused.headers.get("Content-Type")).toMatch(/^text\/html/);
      expect(await refused.text()).toContain("start again here");
    }
    expect(await env.DB.prepare("SELECT count(*) AS n FROM email_codes WHERE key = ?1").bind(await sha256(email)).first("n"))
      .toBe(0);
    // A code asked for here, posted to verify from another site in the same browser, signs nothing in.
    const browser = await atSignin();
    await browser.post("/signin/email", { email });
    const code = await mailedCode(email);
    const forged = await browser.post("/signin/email/verify", { email, code }, { origin: "https://elsewhere.example" });
    expect(forged.status).toBe(403);
    expect(await forged.text()).toContain("start again here");
    expect(browser.cookies.has("cad_session")).toBe(false);
    expect((await browser.post("/signin/email/verify", { email, code })).status).toBe(302);
  });

  it("takes 25 tries an hour of an address's codes, from whatever clients", async () => {
    const email = address();
    for (let tried = 0; tried < 25; tried += 1) {
      expect((await (await atSignin()).post("/signin/email/verify", { email, code: "123456" })).status).toBe(400);
    }
    const past = await (await atSignin()).post("/signin/email/verify", { email, code: "123456" });
    expect(past.status).toBe(429);
    expect(await past.text()).toContain("Too many tries for this address");
  });

  it("mails an address 5 codes an hour", async () => {
    const email = address();
    for (let sent = 0; sent < 5; sent += 1) {
      expect((await (await atSignin()).post("/signin/email", { email })).status).toBe(200);
    }
    const sixth = await (await atSignin()).post("/signin/email", { email });
    expect(sixth.status).toBe(429);
    expect(await sixth.text()).toContain("Too many codes");
  });

  it("refuses an address that is none", async () => {
    const answer = await (await atSignin()).post("/signin/email", { email: "not an address" });
    expect(answer.status).toBe(400);
    expect(answer.headers.get("Content-Type")).toMatch(/^text\/html/);
  });
});

describe("signing up", () => {
  it("makes an account for any address an email code signs in", async () => {
    const email = address("eve");
    const browser = new Browser();
    expect(await browser.signInByEmail(email)).toMatch(/^[A-Za-z0-9_-]{22}$/);
    expect(await env.DB.prepare("SELECT count(*) AS n FROM accounts WHERE email = ?").bind(email).first("n")).toBe(1);
  });

  it("makes an account for an address no account holds, signed in by GitHub", async () => {
    github({ id: 7001, login: "eve", name: null }, [{ email: "eve-gh@example.com", primary: true, verified: true }]);
    const browser = new Browser();
    const trip = await roundTrip(browser, "github");
    expect((await trip.back({ code: "c", state: trip.to.searchParams.get("state")! })).status).toBe(302);
    expect(browser.cookies.has("cad_session")).toBe(true);
    expect(await env.DB.prepare("SELECT count(*) AS n FROM accounts WHERE email = 'eve-gh@example.com'").first("n")).toBe(1);
  });
});

describe("signing in with GitHub", () => {
  it("goes to GitHub with a state bound to the browser, and signs in as the account's verified primary address", async () => {
    const asked = github({ id: 4242, login: "ada", name: "Ada Lovelace" }, [
      { email: "ada-old@example.com", primary: false, verified: true },
      { email: "Ada-GH@example.com", primary: true, verified: true },
    ]);
    const browser = new Browser();
    const trip = await roundTrip(browser, "github", "/device");
    expect(trip.to.origin + trip.to.pathname).toBe("https://github.com/login/oauth/authorize");
    expect(Object.fromEntries(trip.to.searchParams)).toMatchObject({ client_id: "test-github-client",
      redirect_uri: `${ORIGIN}/signin/github/callback`, scope: "read:user user:email" });
    const state = trip.to.searchParams.get("state")!;
    expect(browser.cookies.get("cad_signin")).toBe(state);

    // Another browser cannot end it, nor a state that is not this one.
    const stranger = new Browser();
    expect((await stranger.fetch(`/signin/github/callback?code=c&state=${state}`)).status).toBe(400);
    expect((await trip.back({ code: "c", state: "x".repeat(43) })).status).toBe(400);

    const signed = await trip.back({ code: "the-code", state });
    expect(signed.status).toBe(302);
    expect(signed.headers.get("Location")).toBe("/device");
    expect(browser.cookies.has("cad_signin")).toBe(false);
    const trade = asked.find((request) => request.url.startsWith("https://github.com/login/oauth/access_token"))!;
    expect(Object.fromEntries(new URLSearchParams(await trade.text()))).toMatchObject({ client_id: "test-github-client",
      client_secret: "test-github-secret", code: "the-code" });
    const account = await (await browser.fetch("/v1/account")).json<Record<string, unknown>>();
    expect(account).toMatchObject({ email: "ada-gh@example.com", name: "Ada Lovelace", identities: ["github"] });
    expect(await env.DB.prepare("SELECT account FROM identities WHERE identity = 'github:4242'").first("account")).toBe(account.id);

    // The state works once.
    expect((await trip.back({ code: "the-code", state })).status).toBe(400);
  });

  it("refuses an account whose primary address GitHub has not verified", async () => {
    github({ id: 4343, login: "bob", name: null }, [{ email: "bob@example.com", primary: true, verified: false }]);
    const browser = new Browser();
    const trip = await roundTrip(browser, "github");
    const answer = await trip.back({ code: "c", state: trip.to.searchParams.get("state")! });
    expect(answer.status).toBe(403);
    expect(await answer.text()).toContain("no verified primary email");
  });

  it("joins the account an email code made for the same address", async () => {
    const email = address();
    const browser = new Browser();
    const first = await browser.signInByEmail(email);
    github({ id: 4444, login: "ada", name: "Ada" }, [{ email, primary: true, verified: true }]);
    const other = new Browser();
    const trip = await roundTrip(other, "github");
    await trip.back({ code: "c", state: trip.to.searchParams.get("state")! });
    expect(await other.account()).toBe(first);
    const account = await (await other.fetch("/v1/account")).json<{ identities: string[]; name: string }>();
    expect(account.identities).toEqual(["email", "github"]);
    expect(account.name).toBe("Ada");
  });
});

describe("signing in with Google", () => {
  function google(claims: (asked: { nonce: string }) => Record<string, unknown>, nonce: { value: string }) {
    return providers([["https://oauth2.googleapis.com/token", () =>
      Response.json({ access_token: "ya29.test", id_token: idToken(claims({ nonce: nonce.value })) })]]);
  }

  it("goes to Google with PKCE and a nonce, and signs in as the ID token's verified address", async () => {
    const nonce = { value: "" };
    const asked = google(({ nonce: said }) => ({ iss: "https://accounts.google.com", aud: "test-google-client",
      sub: "1098765", email: "grace@example.com", email_verified: true, name: "Grace Hopper", nonce: said,
      exp: Math.floor(Date.now() / 1000) + 600 }), nonce);
    const browser = new Browser();
    const trip = await roundTrip(browser, "google");
    expect(trip.to.origin + trip.to.pathname).toBe("https://accounts.google.com/o/oauth2/v2/auth");
    const query = Object.fromEntries(trip.to.searchParams);
    expect(query).toMatchObject({ client_id: "test-google-client", redirect_uri: `${ORIGIN}/signin/google/callback`,
      response_type: "code", scope: "openid email profile", code_challenge_method: "S256" });
    nonce.value = query.nonce;
    const signed = await trip.back({ code: "g-code", state: query.state });
    expect(signed.status).toBe(302);
    const trade = Object.fromEntries(new URLSearchParams(await asked[0].text()));
    expect(trade).toMatchObject({ grant_type: "authorization_code", code: "g-code", client_id: "test-google-client",
      client_secret: "test-google-secret" });
    // The verifier sent is the one the challenge was made of.
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(trade.code_verifier)));
    expect(btoa(String.fromCharCode(...digest)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_"))
      .toBe(query.code_challenge);
    expect(await (await browser.fetch("/v1/account")).json()).toMatchObject({ email: "grace@example.com",
      name: "Grace Hopper", identities: ["google"] });
  });

  it("refuses an ID token for another client or nonce, or an address Google has not verified", async () => {
    const nonce = { value: "" };
    let claims: Record<string, unknown> = {};
    google(({ nonce: said }) => ({ iss: "https://accounts.google.com", aud: "test-google-client", sub: "1",
      email: "mallory@example.com", email_verified: true, nonce: said, exp: Math.floor(Date.now() / 1000) + 600,
      ...claims }), nonce);
    for (const [wrong, status] of [[{ aud: "another-client" }, 502], [{ nonce: "replayed" }, 502],
                                   [{ exp: 1 }, 502], [{ email_verified: false }, 403]] as const) {
      claims = wrong;
      const browser = new Browser();
      const trip = await roundTrip(browser, "google");
      nonce.value = trip.to.searchParams.get("nonce")!;
      const answer = await trip.back({ code: "c", state: trip.to.searchParams.get("state")! });
      expect(answer.status, JSON.stringify(wrong)).toBe(status);
      expect(browser.cookies.has("cad_session")).toBe(false);
    }
  });
});

describe("the session", () => {
  it("signs in reads from anywhere, but a change only from the service's own pages, and ends at sign-out", async () => {
    const browser = new Browser();
    await browser.signInByEmail(address());
    expect((await browser.fetch("/v1/account", { origin: "https://elsewhere.example" })).status).toBe(200);
    // Made from another site, or with no origin at all, a change is not the session's.
    for (const origin of ["https://elsewhere.example", "https://mcp.cad.fun", null]) {
      const answer = await browser.fetch("/v1/tokens", { method: "POST", origin,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: "ci" }) });
      expect(answer.status, String(origin)).toBe(401);
    }
    const token = browser.cookies.get("cad_session")!;
    // Sign out posted from another site changes nothing: the browser is not told to forget its cookie either.
    for (const origin of ["https://elsewhere.example", null]) {
      const foreign = await browser.post("/signout", {}, { origin });
      expect(foreign.status).toBe(302);
      expect(foreign.headers.getSetCookie()).toEqual([]);
      expect(browser.cookies.get("cad_session")).toBe(token);
    }
    // Sign out, the account page's form, ends the session on the service, not only in the browser.
    expect((await browser.fetch("/account")).status).toBe(200);
    const out = await browser.post("/signout", {});
    expect(out.status).toBe(302);
    expect(browser.cookies.has("cad_session")).toBe(false);
    expect(await env.DB.prepare("SELECT count(*) AS n FROM sessions WHERE hash = ?").bind(await sha256(token)).first("n")).toBe(0);
    expect((await browser.fetch("/v1/account")).status).toBe(401);
    expect((await api("/v1/account", { headers: { Cookie: `cad_session=${token}` } })).status).toBe(401);
  });

  it("lives 30 days from its last use", async () => {
    const browser = new Browser();
    await browser.signInByEmail(address());
    const hash = await sha256(browser.cookies.get("cad_session")!);
    await env.DB.prepare("UPDATE sessions SET used = '2026-01-01T00:00:00Z', expires = '2099-01-01T00:00:00Z' WHERE hash = ?").bind(hash).run();
    expect((await browser.fetch("/v1/account")).status).toBe(200);
    const renewed = await env.DB.prepare("SELECT used, expires FROM sessions WHERE hash = ?").bind(hash).first<{ used: string; expires: string }>();
    expect(Date.parse(renewed!.expires) - Date.parse(renewed!.used)).toBe(30 * 86_400_000);
    await env.DB.prepare("UPDATE sessions SET expires = '2026-01-01T00:00:00Z' WHERE hash = ?").bind(hash).run();
    expect((await browser.fetch("/v1/account")).status).toBe(401);
  });

  it("leads the pages to /signin and back, and /signin straight on once signed in", async () => {
    const browser = new Browser();
    const account = await browser.fetch("/account");
    expect(account.status).toBe(302);
    expect(account.headers.get("Location")).toBe("/signin?next=%2Faccount");
    const page = await browser.fetch("/signin?next=%2Fdevice");
    expect(page.status).toBe(200);
    const text = await page.text();
    expect(text).toContain('href="/signin/github?next=%2Fdevice"');
    expect(text).toContain('href="/signin/google?next=%2Fdevice"');
    expect(page.headers.get("Content-Security-Policy")).toContain("frame-ancestors 'none'");
    // `next` leads only to this service; anywhere else, and nowhere, is the home.
    for (const next of ["https://elsewhere.example/", "//elsewhere.example/", "/\\elsewhere.example"]) {
      expect(await (await browser.fetch(`/signin?next=${encodeURIComponent(next)}`)).text()).toContain('value="/home"');
    }
    expect(await (await browser.fetch("/signin")).text()).toContain('value="/home"');
    await browser.signInByEmail(address());
    const on = await browser.fetch("/signin?next=%2Fdevice");
    expect(on.status).toBe(302);
    expect(on.headers.get("Location")).toBe("/device");
  });
});
