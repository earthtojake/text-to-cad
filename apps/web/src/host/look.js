/**
 * The look's environment image, which lights a kernel document's regular modes: the engine's own `studio.hdr`, the
 * same in every release's look, which this page's build carries as a file beside its scripts, so the page reads it
 * from its own origin (an engine's page and a share's alike) and asks no engine for it (`@cad/core`'s
 * `provideXbfLookEnvironment`).
 */
import { serverErrorMessage } from "@cad/core/client";

const LOOK_ENVIRONMENT = new URL("../../../../packages/cad/src/cad/_engine/render/studio.hdr", import.meta.url);

/**
 * The bytes of the look's environment image, this page's own copy (`LOOK_ENVIRONMENT`), read from its origin as its
 * scripts are: with the credentials of that origin alone (an engine's page is admitted by its session cookie, and
 * answers 403 to a request without it) and no referrer. A refusal is an error with its `status`.
 * @param {{ fetch?: typeof globalThis.fetch, signal?: AbortSignal }} [options]
 * @returns {Promise<ArrayBuffer>}
 */
export async function lookEnvironment({ fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  const response = await fetchImpl(LOOK_ENVIRONMENT.href, { credentials: "same-origin", referrerPolicy: "no-referrer", signal });
  if (!response.ok) {
    let said = "";
    try { said = serverErrorMessage(await response.json()); } catch { said = ""; }
    throw Object.assign(new Error(`The page answered ${response.status} to the request for the look's environment image${said ? `: ${said}` : "."}`),
      { status: response.status });
  }
  return response.arrayBuffer();
}
