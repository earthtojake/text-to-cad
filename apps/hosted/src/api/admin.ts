/**
 * The operator's routes, `/v1/admin/...` (apps/hosted/ABUSE.md says how they are used): open reports, a report, a
 * share and an account looked into, a share taken down or restored, an account suspended or its suspension lifted, a
 * report resolved. Each answers only a request whose bearer is the Worker's `ADMIN_TOKEN`, compared in constant time
 * (their SHA-256 digests), from an address within `LIMIT_ADMIN`; to anything else (no key set on the Worker, no
 * bearer, another one, an address past its limit, a method or path no route here has) every path under `/v1/admin/`
 * answers the router's own `404`, the same as a path nothing is at. Every change is recorded in `actions`.
 */

import { newId, sha256, same } from "../auth/secrets";
import { clientAddress, json, readAtMost, refuse } from "../http";
import { legacyHeld, legacyRemove } from "../legacy/share";
import type { Context, Route } from "../worker";
import { storageOf } from "./common";
import { zipAnswer } from "./zip";

/** The most characters of an operator's note, resolution or reason. */
const MOST_NOTE = 2000;
const MOST_REASON = 200;

type Action = "takedown" | "restore" | "suspend" | "unsuspend" | "resolve";

function nothing(context: Context): Response {
  return refuse("not_found", `Nothing is at ${context.url.pathname}.`);
}

/** What the bearer is compared with where no key is set: the comparison is made all the same. */
const NO_KEY = "no operator key is set";

/** Whether the request is the operator's (see the module). It does the same work whether a key is set or not, and
 * whatever it is given (the limiter, both digests, their comparison), so how long it takes says nothing of either. */
async function isOperator(context: Context): Promise<boolean> {
  const key = context.env.ADMIN_TOKEN;
  const within = (await context.env.LIMIT_ADMIN.limit({ key: clientAddress(context.request) })).success;
  const given = /^Bearer +(\S+) *$/i.exec(context.request.headers.get("Authorization") ?? "")?.[1] ?? "";
  const matches = same(await sha256(given), await sha256(key || NO_KEY));
  return !!key && within && matches;
}

/** A request's JSON object body (16 KiB at most), `{}` for none; null for one that is not an object. */
async function bodyOf(request: Request): Promise<Record<string, unknown> | null> {
  const raw = await readAtMost(request, 16384, 16384);
  if (raw === null) return null;
  if (raw.byteLength === 0) return {};
  try {
    const parsed = JSON.parse(new TextDecoder().decode(raw));
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

/** A text of the body: trimmed, at most `most` characters; `""` where absent; null where it is no string or too long. */
function text(body: Record<string, unknown>, name: string, most: number): string | null {
  const value = body[name] ?? "";
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed.length <= most ? trimmed : null;
}

async function record(context: Context, action: Action, what: { share?: string | null; account?: string | null;
  report?: string | null; note?: string }): Promise<void> {
  await context.env.DB.prepare("INSERT INTO actions (id, action, share, account, report, note, created) "
    + "VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)").bind(newId(), action, what.share ?? null, what.account ?? null,
    what.report ?? null, what.note ?? "", new Date().toISOString()).run();
}

/** The `report` a change names, where it names one: null for none, or the refusal for one that is not there. */
async function reportNamed(context: Context, body: Record<string, unknown>): Promise<string | null | Response> {
  const report = body.report;
  if (report === undefined || report === null) return null;
  if (typeof report !== "string" || !(await context.env.DB.prepare("SELECT 1 AS hit FROM reports WHERE id = ?1")
    .bind(report).first())) {
    return refuse("not_found", "No report has this id.");
  }
  return report;
}

/** The note and report a change is given, or the refusal that says what is wrong with them. */
async function changeOf(context: Context): Promise<{ note: string; report: string | null; body: Record<string, unknown> }
  | Response> {
  const body = await bodyOf(context.request);
  if (!body) return refuse("bad_request", 'The body is a JSON object: {"report"?: "<id>", "note"?: "<text>"}.');
  const note = text(body, "note", MOST_NOTE);
  if (note === null) return refuse("bad_request", `A note is text of ${MOST_NOTE} characters at most.`);
  const report = await reportNamed(context, body);
  if (report instanceof Response) return report;
  return { note, report, body };
}

// ---- reads --------------------------------------------------------------------------------------------------------

interface ShareRow {
  id: string;
  account: string;
  file: string;
  revision: number;
  with_source: number;
  name: string;
}

async function shareRow(context: Context, id: string): Promise<ShareRow | null> {
  return context.env.DB.prepare("SELECT s.id, s.account, s.file, s.revision, s.with_source, f.name FROM shares s "
    + "JOIN files f ON f.id = s.file WHERE s.id = ?1").bind(id).first<ShareRow>();
}

/** What an operator is shown of a share: whose, which document, whether it is down and why, its reports. */
async function shareView(context: Context, id: string) {
  const { env } = context;
  const [row, takedown, reports, actions] = await Promise.all([
    shareRow(context, id),
    env.DB.prepare("SELECT * FROM takedowns WHERE share = ?1").bind(id).first(),
    env.DB.prepare("SELECT id, reason, state, created FROM reports WHERE share = ?1 ORDER BY created DESC").bind(id).all(),
    env.DB.prepare("SELECT * FROM actions WHERE share = ?1 ORDER BY created DESC").bind(id).all(),
  ]);
  const owner = row && await env.DB.prepare("SELECT id, email, suspended FROM accounts WHERE id = ?1").bind(row.account)
    .first<{ id: string; email: string; suspended: string | null }>();
  return {
    id,
    kind: row ? "share" : (await legacyHeld(env, id)) ? "earlier" : takedown ? "gone" : null,
    link: row ? `${context.url.origin}/s/${id}` : `${context.url.origin}/${id}`,
    account: owner ? { id: owner.id, email: owner.email, suspended: owner.suspended } : (takedown?.account ?? null),
    document: row ? { id: row.file, name: row.name, revision: row.revision, with_source: !!row.with_source } : null,
    taken_down: takedown ?? null,
    reports: reports.results,
    actions: actions.results,
  };
}

async function listReports(context: Context): Promise<Response> {
  const state = context.url.searchParams.get("state") ?? "open";
  if (!["open", "resolved", "all"].includes(state)) return refuse("bad_request", "state is open, resolved or all.");
  const { results } = await context.env.DB.prepare("SELECT * FROM reports WHERE ?1 = 'all' OR state = ?1 "
    + "ORDER BY created LIMIT 500").bind(state).all();
  return json(200, { reports: results });
}

async function getReport(context: Context, id: string): Promise<Response> {
  const report = await context.env.DB.prepare("SELECT * FROM reports WHERE id = ?1").bind(id).first<{ share: string }>();
  if (!report) return refuse("not_found", "No report has this id.");
  const actions = await context.env.DB.prepare("SELECT * FROM actions WHERE report = ?1 ORDER BY created").bind(id).all();
  return json(200, { report, share: await shareView(context, report.share), actions: actions.results });
}

async function getShare(context: Context, id: string): Promise<Response> {
  const view = await shareView(context, id);
  if (view.kind === null) return refuse("not_found", "No share has this id.");
  return json(200, view);
}

/** The share's pinned files and source as a zip, taken down or not: what is preserved of it. */
async function shareZip(context: Context, id: string): Promise<Response> {
  const row = await shareRow(context, id);
  const storage = storageOf(context);
  const read = row && await storage.readManifest(row.account, row.file, row.revision);
  if (!row || !read) return refuse("not_found", "No share of this service has this id (an earlier link is `GET /<id>.zip`).");
  if (!row.with_source) delete read.manifest.source;
  return zipAnswer(context.request, read.manifest, storage.packReader(row.account));
}

async function getAccount(context: Context, id: string): Promise<Response> {
  const { env } = context;
  const account = await env.DB.prepare("SELECT id, email, name, created, suspended, suspended_reason FROM accounts "
    + "WHERE id = ?1").bind(id).first();
  if (!account) return refuse("not_found", "No account has this id.");
  const [shares, actions] = await Promise.all([
    env.DB.prepare("SELECT s.id, f.name, s.revision, s.updated FROM shares s JOIN files f ON f.id = s.file "
      + "WHERE s.account = ?1 ORDER BY s.updated DESC").bind(id).all(),
    env.DB.prepare("SELECT * FROM actions WHERE account = ?1 ORDER BY created DESC").bind(id).all(),
  ]);
  return json(200, { account, shares: shares.results, actions: actions.results });
}

// ---- changes ------------------------------------------------------------------------------------------------------

/** Takes a share down: its id answers `410` for good, and its document (its file, and the same bytes anywhere) is
 * shared again by no one; the share's row and its revision are kept, preserved, for a restore. An earlier service's
 * link is deleted from its bucket. */
async function takedown(context: Context, id: string): Promise<Response> {
  const change = await changeOf(context);
  if (change instanceof Response) return change;
  const { env } = context;
  const row = await shareRow(context, id);
  let sha256: string | null = null;
  if (row) {
    const read = await storageOf(context).readManifest(row.account, row.file, row.revision);
    sha256 = read?.manifest.files[read.manifest.document.file]?.sha256 ?? null;
  } else if (!(await legacyRemove(env, id))
             && !(await env.DB.prepare("SELECT 1 AS hit FROM takedowns WHERE share = ?1").bind(id).first())) {
    return refuse("not_found", "No share has this id.");
  }
  await env.DB.prepare("INSERT INTO takedowns (share, account, file, sha256, created, report) VALUES (?1, ?2, ?3, ?4, ?5, ?6) "
    + "ON CONFLICT (share) DO NOTHING").bind(id, row?.account ?? null, row?.file ?? null, sha256,
    new Date().toISOString(), change.report).run();
  await record(context, "takedown", { share: id, account: row?.account, report: change.report, note: change.note });
  return json(200, await shareView(context, id));
}

/** Lifts a takedown: the share answers again where it is still there (an earlier link deleted is not). */
async function restore(context: Context, id: string): Promise<Response> {
  const change = await changeOf(context);
  if (change instanceof Response) return change;
  const done = await context.env.DB.prepare("DELETE FROM takedowns WHERE share = ?1 RETURNING account").bind(id)
    .first<{ account: string | null }>();
  if (!done) return refuse("not_found", "No share of this id is taken down.");
  await record(context, "restore", { share: id, account: done.account, report: change.report, note: change.note });
  return json(200, await shareView(context, id));
}

/** Suspends an account: `reason` is the one line it is told. Its shares are down, its sessions and tokens answer
 * nothing (or `403 suspended`), and it signs in, publishes and builds no more; nothing of it is deleted. */
async function suspend(context: Context, id: string): Promise<Response> {
  const change = await changeOf(context);
  if (change instanceof Response) return change;
  const reason = text(change.body, "reason", MOST_REASON);
  if (!reason || /[\r\n]/.test(reason)) {
    return refuse("bad_request", `The reason is one line of ${MOST_REASON} characters at most, which the account is told.`);
  }
  const done = await context.env.DB.prepare("UPDATE accounts SET suspended = ?2, suspended_reason = ?3 WHERE id = ?1")
    .bind(id, new Date().toISOString(), reason.replace(/\.+$/, "")).run();
  if (!done.meta.changes) return refuse("not_found", "No account has this id.");
  await record(context, "suspend", { account: id, report: change.report, note: change.note || reason });
  return getAccount(context, id);
}

/** Lifts a suspension: its shares, sessions and tokens answer again. */
async function unsuspend(context: Context, id: string): Promise<Response> {
  const change = await changeOf(context);
  if (change instanceof Response) return change;
  const done = await context.env.DB.prepare("UPDATE accounts SET suspended = NULL, suspended_reason = NULL "
    + "WHERE id = ?1 AND suspended IS NOT NULL").bind(id).run();
  if (!done.meta.changes) return refuse("not_found", "No account of this id is suspended.");
  await record(context, "unsuspend", { account: id, report: change.report, note: change.note });
  return getAccount(context, id);
}

/** Resolves a report with what was done (`resolution`); the daily sweep deletes it a year on. */
async function resolve(context: Context, id: string): Promise<Response> {
  const body = await bodyOf(context.request);
  const resolution = body && text(body, "resolution", MOST_NOTE);
  if (!resolution) {
    return refuse("bad_request", `The body is {"resolution": "<what was done>"}, ${MOST_NOTE} characters at most.`);
  }
  const done = await context.env.DB.prepare("UPDATE reports SET state = 'resolved', resolved = ?2, resolution = ?3 "
    + "WHERE id = ?1 RETURNING share").bind(id, new Date().toISOString(), resolution).first<{ share: string }>();
  if (!done) return refuse("not_found", "No report has this id.");
  await record(context, "resolve", { share: done.share, report: id, note: resolution });
  return getReport(context, id);
}

// ---- the table ----------------------------------------------------------------------------------------------------

type Operation = (context: Context, id: string) => Promise<Response>;

/** Each operation: its method, its path under `/v1/admin/` (`(id)` an id), and what answers. */
const OPERATIONS: [string, RegExp, Operation][] = [
  ["GET", /^reports$/, (context: Context) => listReports(context)],
  ["GET", /^reports\/(id)$/, getReport],
  ["POST", /^reports\/(id)\/resolve$/, resolve],
  ["GET", /^shares\/(id)$/, getShare],
  ["GET", /^shares\/(id)\/zip$/, shareZip],
  ["POST", /^shares\/(id)\/takedown$/, takedown],
  ["POST", /^shares\/(id)\/restore$/, restore],
  ["GET", /^accounts\/(id)$/, getAccount],
  ["POST", /^accounts\/(id)\/suspend$/, suspend],
  ["POST", /^accounts\/(id)\/unsuspend$/, unsuspend],
].map(([method, pattern, operation]) => [method as string,
  new RegExp((pattern as RegExp).source.replace("(id)", "([A-Za-z0-9_-]{22})")), operation as Operation]);

/** Every request under `/v1/admin/`. */
async function admin(context: Context): Promise<Response> {
  if (!(await isOperator(context))) return nothing(context);
  const method = context.request.method === "HEAD" ? "GET" : context.request.method;
  for (const [each, pattern, operation] of OPERATIONS) {
    const found = pattern.exec(context.params.rest);
    if (found && each === method) return operation(context, found[1] ?? "");
  }
  return nothing(context);
}

/** One route takes every method under `/v1/admin/`, so the router's own `405` says nothing of what is there. */
export const ADMIN_ROUTES: Route[] = [
  { path: "/v1/admin/:rest+", methods: Object.fromEntries(["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    .map((method) => [method, { access: "public" as const, handler: admin }])) },
];
