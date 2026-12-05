/** Answers: JSON, a refusal, and the headers every answer carries. */

/** The refusals' words, each with its status: a word is for a program, the hint beside it for a person. */
export const REFUSALS = {
  bad_request: 400,
  bad_pack: 400,
  // The earlier share service's, which its links' reads and deletes still answer.
  bad_id: 400,
  bad_pack_id: 400,
  bad_secret: 400,
  unauthorized: 401,
  forbidden: 403,
  quota_exceeded: 403,
  // An account an operator suspended: its credentials answer this, with the operator's one line, until it is lifted.
  suspended: 403,
  not_found: 404,
  method_not_allowed: 405,
  conflict: 409,
  missing_packs: 409,
  gone: 410,
  length_required: 411,
  too_large: 413,
  rate_limited: 429,
  busy: 429,
} as const;

export type Refusal = keyof typeof REFUSALS;

/** A JSON answer. */
export function json(status: number, body: unknown, headers: HeadersInit = {}): Response {
  const answer = new Response(JSON.stringify(body), { status, headers });
  answer.headers.set("Content-Type", "application/json; charset=utf-8");
  return answer;
}

/** `{"error": word, "hint": hint, ...more}` with the word's status. */
export function refuse(word: Refusal, hint: string, more: Record<string, unknown> = {},
                       headers: HeadersInit = {}): Response {
  return json(REFUSALS[word], { error: word, hint, ...more }, headers);
}

/** Every answer: never indexed, and not kept by any cache unless it says how itself. */
export function finished(answer: Response): Response {
  const mutable = new Response(answer.body, answer);
  mutable.headers.set("X-Robots-Tag", "noindex, nofollow");
  if (!mutable.headers.has("Cache-Control")) mutable.headers.set("Cache-Control", "no-store");
  return mutable;
}

/** A request's `Content-Length`, or null where it has none that is a whole number. */
export function lengthOf(request: Request): number | null {
  const length = request.headers.get("Content-Length");
  return length !== null && /^\d+$/.test(length) ? Number(length) : null;
}

/** The body, or null where it runs past `limit` (whatever Content-Length claimed). It is read into one buffer of the
 * length declared, so a body near the cap is held once, not twice. */
export async function readAtMost(request: Request, declared: number, limit: number): Promise<Uint8Array | null> {
  if (!request.body) return new Uint8Array(0);
  const reader = request.body.getReader();
  let body = new Uint8Array(Math.min(declared, limit));
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    if (total + value.byteLength > limit) {
      await reader.cancel();
      return null;
    }
    if (total + value.byteLength > body.byteLength) {
      const grown = new Uint8Array(total + value.byteLength);
      grown.set(body.subarray(0, total));
      body = grown;
    }
    body.set(value, total);
    total += value.byteLength;
  }
  return total === body.byteLength ? body : body.subarray(0, total);
}

/** The client's address, which Cloudflare sets on every request it passes to the Worker. */
export function clientAddress(request: Request): string {
  return request.headers.get("CF-Connecting-IP") || "unknown";
}

/** Whether `limiter` lets the client through: by its address, or by `account` where a signed-in account is counted
 * instead. A refusal names what was limited, and whose, and says to wait a minute. */
export async function limited(limiter: RateLimit, request: Request, what: string, account?: string): Promise<Response | null> {
  const { success } = await limiter.limit({ key: account ?? clientAddress(request) });
  return success ? null : refuse("rate_limited", `Too many ${what} from this ${account ? "account" : "address"}. Wait a minute.`,
                                 {}, { "Retry-After": "60" });
}
