/** The service's ids: an account's, a file's, a share's, a build's, an export's. */

/** 16 random bytes, base64url without padding: 22 characters, never starting with `-`, which a command line reads
 * as an option. */
export function newId(): string {
  for (;;) {
    const id = base64url(crypto.getRandomValues(new Uint8Array(16)));
    if (!id.startsWith("-")) return id;
  }
}

/** A secret of 32 random bytes, base64url: 43 characters. */
export function newSecret(): string {
  return base64url(crypto.getRandomValues(new Uint8Array(32)));
}

/** An id's form: 22 base64url characters. */
export const ID = /^[A-Za-z0-9_-]{22}$/;

export function base64url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** The lowercase hex SHA-256 of bytes, or of a text's UTF-8. */
export async function sha256Hex(data: Uint8Array | ArrayBuffer | string): Promise<string> {
  const bytes = typeof data === "string" ? new TextEncoder().encode(data) : data;
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)));
}

export function hex(bytes: Uint8Array): string {
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}
