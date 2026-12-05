import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { sha256 } from "../src/auth/secrets";
import { api, Browser, form, ORIGIN } from "./browser";
import { answer, error, intervalPassed, type Pair, person, poll, refresh, signedInComputer, start }
  from "./computer";

describe("the device flow", () => {
  it("starts with a code for a person and one for the computer, as cad login reads them", async () => {
    const flow = await start();
    expect(flow.user_code).toMatch(/^[BCDFGHJKLMNPQRSTVWXZ]{4}-[BCDFGHJKLMNPQRSTVWXZ]{4}$/);
    expect(flow.device_code).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(flow).toMatchObject({ verification_uri: `${ORIGIN}/device`,
      verification_uri_complete: `${ORIGIN}/device?code=${flow.user_code}`, expires_in: 600, interval: 5 });
    // KV keeps the device code's digest, never the code.
    expect(await env.OAUTH_KV.get(`device:${await sha256(flow.device_code)}`)).not.toBeNull();
    expect((await env.OAUTH_KV.list()).keys.some((key) => key.name.includes(flow.device_code))).toBe(false);

    const other = await api("/oauth/device", form({ client_id: "another-app" }));
    expect(other.status).toBe(401);
    expect(await other.json()).toMatchObject({ error: "invalid_client" });
  });

  it("starts at most 10 flows a minute from one address", async () => {
    const from = { "CF-Connecting-IP": "192.0.2.10" };
    for (let started = 0; started < 10; started += 1) {
      const flow = form({ client_id: "cad-cli" });
      expect((await api("/oauth/device", { ...flow, headers: { ...flow.headers, ...from } })).status).toBe(200);
    }
    const flow = form({ client_id: "cad-cli" });
    const refused = await api("/oauth/device", { ...flow, headers: { ...flow.headers, ...from } });
    expect(refused.status).toBe(429);
    expect(refused.headers.get("Retry-After")).toBe("60");
    expect(await refused.json()).toMatchObject({ error: "rate_limited" });
  });

  it("answers authorization_pending until the person answers, and slow_down to an ask sooner than the interval", async () => {
    const flow = await start();
    expect(await error(await poll(flow.device_code))).toBe("authorization_pending");
    expect(await error(await poll(flow.device_code))).toBe("slow_down");
    // The interval grew by 5 seconds: an ask 5 seconds on is still too soon.
    const key = `device:${await sha256(flow.device_code)}`;
    const kept = await env.OAUTH_KV.get<{ interval: number; asked: number }>(key, "json");
    expect(kept!.interval).toBe(10);
    await env.OAUTH_KV.put(key, JSON.stringify({ ...kept, asked: Date.now() - 5000 }));
    expect(await error(await poll(flow.device_code))).toBe("slow_down");
    await intervalPassed(flow.device_code);
    expect(await error(await poll(flow.device_code))).toBe("authorization_pending");
  });

  it("gives the tokens once allowed, once, for the person's account and the API", async () => {
    const { browser, account } = await person();
    const flow = await start();
    // The page asks for a session first, and comes back to the code.
    const anonymous = await new Browser().fetch(flow.verification_uri_complete);
    expect(anonymous.status).toBe(302);
    expect(anonymous.headers.get("Location")).toBe(`/signin?next=${encodeURIComponent(`/device?code=${flow.user_code}`)}`);

    const done = await answer(browser, flow, "allow");
    expect(done.status).toBe(200);
    expect(await done.text()).toContain("cad is signed in");
    const tokens = await poll(flow.device_code);
    expect(tokens.status).toBe(200);
    const pair = await tokens.json<Pair & { resource: string }>();
    expect(pair).toMatchObject({ expires_in: 3600, scope: "cad:read cad:build", resource: `${ORIGIN}/v1` });
    expect(pair.token_type.toLowerCase()).toBe("bearer");
    expect(pair.access_token.split(":")[0]).toBe(account);
    const me = await api("/v1/account", { token: pair.access_token });
    expect(me.status).toBe(200);
    expect(await me.json()).toMatchObject({ id: account, identities: ["email"] });

    // A flow answers with tokens once, and its code is no longer on the page.
    expect(await error(await poll(flow.device_code))).toBe("invalid_grant");
    expect((await browser.fetch(`/device?code=${flow.user_code}`)).status).toBe(404);
  });

  it("says which account it would sign in, when cad login asked, and how to sign in as someone else", async () => {
    const { browser } = await person();
    const email = (await (await browser.fetch("/v1/account")).json<{ email: string }>()).email;
    const flow = await start();
    const key = `device:${await sha256(flow.device_code)}`;
    const kept = await env.OAUTH_KV.get<{ expires: number }>(key, "json");
    await env.OAUTH_KV.put(key, JSON.stringify({ ...kept, expires: kept!.expires - 2 * 60_000 - 5000 }));
    const text = await (await browser.fetch(`/device?code=${flow.user_code}`)).text();
    expect(text).toContain(`Signed in as <strong>${email}</strong>.`);
    expect(text).toContain("cad login asked for it 2 minutes ago.");
    expect(text).toContain("Allow it only if you have just run cad login yourself");
    // Signing out there comes back to the code, signed in as someone else.
    const out = await browser.post("/signout", { next: `/device?code=${flow.user_code}` });
    expect(out.headers.get("Location")).toBe(`/signin?next=${encodeURIComponent(`/device?code=${flow.user_code}`)}`);
    expect(browser.cookies.has("cad_session")).toBe(false);
  });

  it("answers access_denied once the person denies it", async () => {
    const { browser } = await person();
    const flow = await start();
    const done = await answer(browser, flow, "deny");
    expect(await done.text()).toContain("Sign-in denied");
    expect(await error(await poll(flow.device_code))).toBe("access_denied");
  });

  it("answers expired_token once the code's 10 minutes are out, and the page no longer takes it", async () => {
    const { browser } = await person();
    const flow = await start();
    const key = `device:${await sha256(flow.device_code)}`;
    const kept = await env.OAUTH_KV.get<{ expires: number }>(key, "json");
    await env.OAUTH_KV.put(key, JSON.stringify({ ...kept, expires: Date.now() - 1 }));
    expect((await browser.fetch(`/device?code=${flow.user_code}`)).status).toBe(404);
    expect((await browser.post("/device", { code: flow.user_code, decision: "allow" })).status).toBe(404);
    expect(await error(await poll(flow.device_code))).toBe("expired_token");
    expect(await error(await poll("no-such-code"))).toBe("invalid_grant");
  });

  it("takes an answer only from the person's own page", async () => {
    const { browser } = await person();
    const flow = await start();
    const forged = await browser.post("/device", { code: flow.user_code, decision: "allow" }, { origin: "https://elsewhere.example" });
    expect(forged.status).toBe(302);
    expect(forged.headers.get("Location")).toMatch(/^\/signin/);
    expect(await error(await poll(flow.device_code))).toBe("authorization_pending");
  });
});

describe("a computer's tokens", () => {
  it("rotate the refresh token on each use, the one before good until the new one is used", async () => {
    const { browser } = await person();
    const first = await signedInComputer(browser);
    const second = await refresh(first.refresh_token);
    expect(second.status).toBe(200);
    const pair = await second.json<Pair>();
    expect(pair.refresh_token).not.toBe(first.refresh_token);
    expect(pair.access_token).not.toBe(first.access_token);
    expect((await api("/v1/account", { token: pair.access_token })).status).toBe(200);
    // A pair whose answer was lost is asked for again with the token before.
    const retried = await refresh(first.refresh_token);
    expect(retried.status).toBe(200);
    const third = await (await refresh((await retried.json<Pair>()).refresh_token)).json<Pair>();
    expect((await api("/v1/account", { token: third.access_token })).status).toBe(200);
  });

  it("end their whole grant when a refresh token rotated away is used again", async () => {
    const { browser } = await person();
    const first = await signedInComputer(browser);
    const second = await (await refresh(first.refresh_token)).json<Pair>();
    const third = await (await refresh(second.refresh_token)).json<Pair>();
    // The first is two rotations old: whoever presents it is not the computer that holds the third.
    const reused = await refresh(first.refresh_token);
    expect(await error(reused)).toBe("invalid_grant");
    expect(await error(await refresh(third.refresh_token))).toBe("invalid_grant");
    expect((await api("/v1/account", { token: third.access_token })).status).toBe(401);
  });

  it("end at cad logout's revocation, which answers 200 whatever it is given", async () => {
    const { browser } = await person();
    const pair = await signedInComputer(browser);
    const revoked = await api("/oauth/revoke", form({ token: pair.refresh_token, client_id: "cad-cli" }));
    expect(revoked.status).toBe(200);
    expect(await error(await refresh(pair.refresh_token))).toBe("invalid_grant");
    expect((await api("/v1/account", { token: pair.access_token })).status).toBe(401);
    expect((await api("/oauth/revoke", form({ token: "nothing", client_id: "cad-cli" }))).status).toBe(200);
  });

  it("are a grant each computer's own: signing in a second computer leaves the first signed in", async () => {
    const { browser } = await person();
    const laptop = await signedInComputer(browser);
    const desktop = await signedInComputer(browser);
    expect((await refresh(laptop.refresh_token)).status).toBe(200);
    expect((await refresh(desktop.refresh_token)).status).toBe(200);
  });

  it("are refused for a token that is not the service's", async () => {
    for (const token of ["nope", "a:b:c", `${"A".repeat(22)}:grant:secret`]) {
      const answer = await api("/v1/account", { token });
      expect(answer.status).toBe(401);
      expect(await answer.json()).toMatchObject({ error: "unauthorized" });
    }
  });
});
