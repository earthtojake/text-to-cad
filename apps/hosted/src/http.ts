/** Answers: JSON, a refusal, and the headers every answer carries. */

/** The refusals' words, each with its status: a word is for a program, the hint beside it for a person. */
export const REFUSALS = {
  bad_request: 400,
  bad_pack: 400,
  unauthorized: 401,
  forbidden: 403,
  quota_exceeded: 403,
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
