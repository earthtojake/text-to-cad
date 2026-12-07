import { createDerivedClient, type HostedAddress, type HostedService } from '@cad/core/client';
import { TUNNEL_ORIGIN } from '../host/parts';

/**
 * The hosted service's reads of one document or share (`@cad/core`'s `HostedService`, which `openHosted` opens), each
 * a `cad_http` call (`tunnel`): the reads the web viewer's page of it makes on its own origin, made here through the
 * MCP server, as the token's account. A document's are `/v1/documents/<id>/manifest`, its packs and a revision's
 * pieces (what a page reads of its .xbf, read-only); a share's `/v1/shares/<id>`, its packs and pieces. A manifest is asked for with the revision the page holds (`If-None-Match`), which the
 * service answers 304 while it is current. A refusal is an error with its status (a 404: the document or share is
 * not there, or not the account's), in the service's own words where it said any.
 */
export function tunnelHostedService(address: HostedAddress, tunnel: typeof fetch): HostedService {
  const share = address.kind === 'share';
  const api = `${TUNNEL_ORIGIN}/v1/${share ? 'shares' : 'documents'}/${encodeURIComponent(address.id)}`;
  return {
    async manifest({ signal, revision } = {}) {
      const response = await tunnel(share ? api : `${api}/manifest`, { signal,
        ...(revision ? { headers: { 'If-None-Match': `"${revision}"` } } : {}) });
      if (response.status === 304) return null;
      if (!response.ok) throw await refusal(response, share ? 'This shared model is not there.' : 'This file is not in your account.');
      const named = response.headers.get('Cad-Revision') || /^(?:W\/)?"([^"]+)"$/.exec(response.headers.get('ETag') || '')?.[1] || '';
      if (!named) throw new Error('The service named no revision of this document.');
      return { revision: named, manifest: await response.arrayBuffer() };
    },
    async pack(pack, { signal } = {}) {
      const response = await tunnel(`${api}/packs/${encodeURIComponent(pack)}`, { signal });
      if (!response.ok) throw await refusal(response, 'The service did not give a part of this document.');
      return response.arrayBuffer();
    },
    derived: (revision) => createDerivedClient({ url: `${api}/pieces?revision=${encodeURIComponent(revision)}`,
      fetch: tunnel, name: 'service' }),
  };
}

/** A refusal as an error: its status, and the service's hint (`{"error", "hint"}`) where it gave one. */
async function refusal(response: Response, fallback: string): Promise<Error> {
  let hint = '';
  try {
    const said = await response.json() as { hint?: unknown };
    if (typeof said?.hint === 'string') hint = said.hint.trim();
  } catch { hint = ''; }
  return Object.assign(new Error(response.status === 404 ? fallback : hint || `${fallback} (HTTP ${response.status})`),
    { status: response.status });
}
