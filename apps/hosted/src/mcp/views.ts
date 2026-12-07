/** The views an account has open: each a CAD page an agent app shows, which reports in with `cad_sync` about once a
 * second. The account's object keeps them (in memory: a view that is not heard from again is gone, and one that is
 * comes back at its next sync), for `cad_show`, which switches one to a document; and `cad_open`, `cad_show` and
 * `cad_sync` as the MCP server answers them. Everywhere else the document's link is the view: `<origin>/p/<id>`, a
 * share's or the account's own document's, which open in a browser (the account's own signed in to the service). */

import { ID } from "../ids";
import type { Context } from "../worker";

/** A view not heard from in this long is dropped. */
export const VIEW_SECONDS = 60;
/** The most views an account keeps; past it, the one heard from longest ago goes. */
export const MAX_VIEWS = 32;
/** The most documents one sync asks after. */
export const MAX_WATCHED = 32;

/** A document as a view is told to show it. */
export interface Shown {
  /** The file's id; for a share, the share's. */
  document: string;
  name: string;
  link: string;
  /** What `link` is the page of, which its address does not say: the account's own document or a share. */
  kind: "document" | "share";
}

/** Who opens a page's link of `kind`, which its address does not say, in the words every answer that gives one says
 * it in. */
export function whoOpens(kind: Shown["kind"]): string {
  return kind === "share" ? "a share: anyone with the link" : "your own document: only you, signed in";
}

interface View {
  /** What it said it shows. */
  shows: string | null;
  heard: number;
  /** What `cad_show` asked of it, until its next sync takes it. */
  asked: Shown | null;
}

/** An account's views. */
export class Views {
  private views = new Map<string, View>();

  /** A view reports in: it is kept, and takes what `cad_show` asked of it since, if anything. */
  sync(id: string, shows: string | null, now: number): Shown | null {
    this.drop(now);
    const view = this.views.get(id) ?? { shows: null, heard: now, asked: null };
    this.views.delete(id);
    this.views.set(id, { shows: view.asked?.document ?? shows, heard: now, asked: null });
    while (this.views.size > MAX_VIEWS) this.views.delete(this.views.keys().next().value!);
    return view.asked;
  }

  /** `shown` asked of the view `id`, or where none is named (or it is gone) of the one heard from last: its id, or
   * null where no view is open. */
  show(shown: Shown, id: string | null, now: number): string | null {
    this.drop(now);
    const target = id !== null && this.views.has(id) ? id : [...this.views.keys()].at(-1) ?? null;
    if (target !== null) this.views.get(target)!.asked = shown;
    return target;
  }

  private drop(now: number): void {
    for (const [id, view] of this.views) if (now - view.heard > VIEW_SECONDS * 1000) this.views.delete(id);
  }
}

/** What the Worker asks of an account's object about its views, over RPC. */
export interface ViewCalls {
  syncView(view: string, shows: string | null): Promise<Shown | null>;
  showInView(shown: Shown, view: string | null): Promise<string | null>;
}

export function viewsOf(context: Context): ViewCalls {
  const { env } = context;
  return env.ACCOUNT.get(env.ACCOUNT.idFromName(context.caller!.account)) as unknown as ViewCalls;
}

/** Whether `id` may name a view: what a page makes up for itself, kept short. */
export function viewId(id: unknown): id is string {
  return typeof id === "string" && /^[A-Za-z0-9_.:-]{1,64}$/.test(id);
}

/** Whether `id` is a document's id as a sync asks after it. */
export function watchable(id: unknown): id is string {
  return typeof id === "string" && ID.test(id);
}
