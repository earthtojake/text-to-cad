/** Answers: JSON, a refusal, and the headers every answer carries. */

/** The refusals' words, each with its status: a word is for a program, the hint beside it for a person. */
export const REFUSALS = {
  bad_request: 400,
  bad_pack: 400,
  unauthorized: 401,
  forbidden: 403,
  quota_exceeded: 403,
  // An account an operator suspended: its credentials answer this, with the operator's one line, until it is lifted.
  suspended: 403,
  not_found: 404,
  method_not_allowed: 405,
  // A read whose answer is sent gzip alone, asked by a client that takes none.
  not_acceptable: 406,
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

/** The client every limit counts a request against, by the address Cloudflare sets on every request it passes to the
 * Worker (`CF-Connecting-IP`): an IPv4 address itself, an IPv6 one by its /64 (`2001:db8:1:2::/64`), the network one
 * subscriber is handed, so its other addresses are the same client; `unknown` for a request that says none or none
 * that parses. */
export function clientAddress(request: Request): string {
  return clientKey(request.headers.get("CF-Connecting-IP") ?? "");
}

/** The client of an address as `clientAddress` counts it. An IPv4-mapped IPv6 address is its IPv4 one. */
export function clientKey(address: string): string {
  const text = address.trim();
  if (ipv4(text)) return text;
  const groups = ipv6(text);
  if (!groups) return "unknown";
  if (groups.slice(0, 5).every((group) => group === 0) && groups[5] === 0xffff) {
    return [groups[6] >> 8, groups[6] & 255, groups[7] >> 8, groups[7] & 255].join(".");
  }
  return `${groups.slice(0, 4).map((group) => group.toString(16)).join(":")}::/64`;
}

/** Whether `text` is a dotted IPv4 address: four decimal parts of 0 to 255, no leading zero. */
function ipv4(text: string): boolean {
  const parts = text.split(".");
  return parts.length === 4 && parts.every((part) => /^(0|[1-9]\d{0,2})$/.test(part) && Number(part) <= 255);
}

/** The eight 16-bit groups of an IPv6 address (`::` expanded, a dotted IPv4 tail taken as two groups); null for what
 * is none. */
function ipv6(text: string): number[] | null {
  if (!/^[0-9A-Fa-f:.]+$/.test(text) || text.split("::").length > 2) return null;
  const [head, tail] = text.includes("::") ? text.split("::") : [text, null];
  const part = (side: string): number[] | null => {
    if (!side) return [];
    const words: number[] = [];
    const pieces = side.split(":");
    for (const [index, piece] of pieces.entries()) {
      if (index === pieces.length - 1 && piece.includes(".")) {
        if (!ipv4(piece)) return null;
        const [a, b, c, d] = piece.split(".").map(Number);
        words.push((a << 8) | b, (c << 8) | d);
      } else if (/^[0-9A-Fa-f]{1,4}$/.test(piece)) {
        words.push(parseInt(piece, 16));
      } else {
        return null;
      }
    }
    return words;
  };
  const before = part(head);
  const after = tail === null ? [] : part(tail);
  if (!before || !after) return null;
  // A dotted tail ends the address: it cannot stand before `::`.
  if (tail !== null && head.includes(".")) return null;
  if (tail === null) return before.length === 8 ? before : null;
  const missing = 8 - before.length - after.length;
  return missing >= 1 ? [...before, ...new Array<number>(missing).fill(0), ...after] : null;
}

/** Whether `limiter` lets the client through: by its address, or by `account` where a signed-in account is counted
 * instead. A refusal names what was limited, and whose, and says to wait a minute. */
export async function limited(limiter: RateLimit, request: Request, what: string, account?: string,
                              bucket?: string): Promise<Response | null> {
  // A bucket of its own counts apart, by the same key (`<bucket>/<key>`): the same limit, its own count.
  const key = account ?? clientAddress(request);
  const { success } = await limiter.limit({ key: bucket ? `${bucket}/${key}` : key });
  return success ? null : refuse("rate_limited", `Too many ${what} from this ${account ? "account" : "address"}. Wait a minute.`,
                                 {}, { "Retry-After": "60" });
}
