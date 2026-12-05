// The look's environment image, which lights a kernel document's regular modes: the engine's own `studio.hdr`, the
// same in every release's look. The CAD app is one HTML resource with no asset directory behind it, so its build
// inlines the image (58 KB) as a data: URL, which the page reads as any other of its own bytes: no engine is asked for
// it, through the tunnel or directly (`@cad/core`'s `provideXbfLookEnvironment`).
const LOOK_ENVIRONMENT = new URL('../../../../packages/cad/src/cad/_engine/render/studio.hdr', import.meta.url);

/** The bytes of the look's environment image, the page's own copy (`LOOK_ENVIRONMENT`). */
export async function lookEnvironment({ signal }: { signal?: AbortSignal } = {}): Promise<ArrayBuffer> {
  const response = await fetch(LOOK_ENVIRONMENT.href, { signal });
  if (!response.ok) throw Object.assign(new Error(`The look's environment image did not read (${response.status}).`), { status: response.status });
  return response.arrayBuffer();
}
