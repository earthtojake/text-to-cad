/** The routes of signing in and of the account: the pages, the authorization server's, the device flow's,
 * `/v1/account` and `/v1/tokens`. */

import { accountRoute, deleteAccountRoute } from "../api/account";
import { accountActionRoute, accountPageRoute } from "../pages/account";
import type { Route } from "../worker";
import { deviceAnswerRoute, devicePageRoute, deviceStart } from "./device";
import { emailSend, emailVerify } from "./email";
import { githubCallback, githubStart } from "./github";
import { googleCallback, googleStart } from "./google";
import { authorizeRoute, consentRoute, providerRoute, revokeRoute, tokenRoute } from "./provider";
import { signinRoute, signoutRoute } from "./signin";
import { tokensListRoute, tokensMakeRoute, tokensRevokeRoute } from "./tokens";

export const AUTH_ROUTES: Route[] = [
  // The pages: each asks for the session itself, and leads to /signin where there is none.
  { path: "/signin", methods: { GET: { access: "public", handler: signinRoute } } },
  { path: "/signin/github", methods: { GET: { access: "public", handler: githubStart } } },
  { path: "/signin/github/callback", methods: { GET: { access: "public", handler: githubCallback } } },
  { path: "/signin/google", methods: { GET: { access: "public", handler: googleStart } } },
  { path: "/signin/google/callback", methods: { GET: { access: "public", handler: googleCallback } } },
  { path: "/signin/email", methods: { POST: { access: "public", handler: emailSend } } },
  { path: "/signin/email/verify", methods: { POST: { access: "public", handler: emailVerify } } },
  { path: "/signout", methods: { POST: { access: "public", handler: signoutRoute } } },
  { path: "/device", methods: {
    GET: { access: "public", handler: devicePageRoute },
    POST: { access: "public", handler: deviceAnswerRoute },
  } },
  { path: "/account", methods: {
    GET: { access: "public", handler: accountPageRoute },
    POST: { access: "public", handler: accountActionRoute },
  } },

  // The authorization server (RFC 8414, 6749, 7009, 7591, 8628). OPTIONS answers a browser's preflight.
  { path: "/.well-known/oauth-authorization-server", methods: {
    GET: { access: "public", handler: providerRoute },
    OPTIONS: { access: "public", handler: providerRoute },
  } },
  { path: "/oauth/authorize", methods: {
    GET: { access: "public", handler: authorizeRoute },
    POST: { access: "public", handler: consentRoute },
  } },
  { path: "/oauth/token", methods: {
    POST: { access: "public", handler: tokenRoute },
    OPTIONS: { access: "public", handler: providerRoute },
  } },
  { path: "/oauth/revoke", methods: { POST: { access: "public", handler: revokeRoute } } },
  { path: "/oauth/register", methods: {
    POST: { access: "public", handler: providerRoute },
    OPTIONS: { access: "public", handler: providerRoute },
  } },
  { path: "/oauth/device", methods: { POST: { access: "public", handler: deviceStart } } },

  // The account, read by a bearer token or the browser; deleted, and its personal tokens made, listed and revoked,
  // only by the browser signed in.
  { path: "/v1/account", methods: {
    GET: { access: "account", cookie: true, handler: accountRoute },
    DELETE: { access: "session", handler: deleteAccountRoute },
  } },
  { path: "/v1/tokens", methods: {
    GET: { access: "session", handler: tokensListRoute },
    POST: { access: "session", handler: tokensMakeRoute },
  } },
  { path: "/v1/tokens/:id", methods: { DELETE: { access: "session", handler: tokensRevokeRoute } } },
];
