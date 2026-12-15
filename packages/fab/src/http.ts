import { VendorError, type VendorContext, type VendorErrorCode } from "./vendor.js";

function codeForStatus(status: number): VendorErrorCode {
  if (status === 401 || status === 403) return "auth";
  if (status === 404) return "not-found";
  if (status === 429) return "rate-limited";
  if (status >= 400 && status < 500) return "rejected";
  return "vendor-failure";
}

/**
 * Fetch JSON from a vendor and turn every failure into a `VendorError`.
 * The body comes back as `unknown`: parse it into a domain type before use.
 */
export async function fetchJson(
  ctx: VendorContext,
  url: string | URL,
  init: RequestInit = {},
): Promise<unknown> {
  let response: Response;
  try {
    response = await ctx.fetch(url, { ...init, signal: ctx.signal });
  } catch (cause) {
    const host = new URL(url).host;
    throw new VendorError("vendor-failure", `Could not reach ${host}.`, { cause });
  }
  const text = await response.text();
  if (!response.ok) {
    const detail = text.slice(0, 300).trim();
    throw new VendorError(
      codeForStatus(response.status),
      `${new URL(url).host} answered ${response.status}${detail ? `: ${detail}` : "."}`,
    );
  }
  try {
    return JSON.parse(text);
  } catch (cause) {
    throw new VendorError(
      "vendor-failure",
      `${new URL(url).host} answered ${response.status} with a body that is not JSON.`,
      { cause },
    );
  }
}
