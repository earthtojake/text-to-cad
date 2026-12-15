import { z } from "zod";
import { fetchJson } from "../http.js";
import { VendorError, type VendorContext } from "../vendor.js";

export async function request<T>(
  ctx: VendorContext, url: string | URL, schema: z.ZodType<T>, init: RequestInit = {},
): Promise<T> {
  let data: unknown;
  try {
    data = await fetchJson(ctx, url, { ...init, redirect: "error" });
  } catch (error) {
    if (ctx.signal.aborted) throw ctx.signal.reason;
    // Upstream errors can echo credentials or private file data.
    throw new VendorError(error instanceof VendorError ? error.code : "vendor-failure",
      `Request to ${new URL(url).hostname} failed.`);
  }
  const parsed = schema.safeParse(data);
  if (!parsed.success) throw new VendorError("vendor-failure", "Unexpected vendor response.");
  return parsed.data;
}

export function credential(ctx: VendorContext, name: string): string {
  const value = ctx.env[name];
  if (!value?.trim()) throw new VendorError("auth", `Missing ${name}.`);
  return value;
}

export async function token(ctx: VendorContext, endpoint: string, id: string, secret: string) {
  const result = await request(ctx, endpoint, z.object({ access_token: z.string().min(1) }), {
    method: "POST",
    body: new URLSearchParams({ grant_type: "client_credentials", client_id: id, client_secret: secret }),
  });
  return result.access_token;
}
