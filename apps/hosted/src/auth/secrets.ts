/** Random values and their digests: ids, secrets, and the SHA-256 that is kept in a secret's place. */

const UTF8 = new TextEncoder();

/** `bytes` as base64url, without padding. */
export function base64url(bytes: Uint8Array): string {
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** `count` random bytes as base64url: 32 make a secret of 43 characters. */
export function secret(count = 32): string {
  return base64url(crypto.getRandomValues(new Uint8Array(count)));
}

/** An id: 16 random bytes, base64url, 22 characters, never starting `-` (a command line would read it as an
 * option). */
export function newId(): string {
  for (;;) {
    const id = secret(16);
    if (!id.startsWith("-")) return id;
  }
}

/** The lowercase hex SHA-256 of `text`'s UTF-8: what is kept of a secret. */
export async function sha256(text: string): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", UTF8.encode(text)));
  return [...digest].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** The base64url SHA-256 of `text`: a PKCE challenge of a verifier (RFC 7636, S256). */
export async function challenge(text: string): Promise<string> {
  return base64url(new Uint8Array(await crypto.subtle.digest("SHA-256", UTF8.encode(text))));
}

/** Whether two strings are equal, in a time that does not depend on where they first differ. */
export function same(a: string, b: string): boolean {
  const left = UTF8.encode(a);
  const right = UTF8.encode(b);
  if (left.byteLength !== right.byteLength) return false;
  return crypto.subtle.timingSafeEqual(left, right);
}

/** A time as the tables keep it: ISO 8601 UTC to the second (`2026-12-04T09:00:00Z`), now by default. */
export function stamp(at = Date.now()): string {
  return new Date(at).toISOString().replace(/\.\d{3}Z$/, "Z");
}
