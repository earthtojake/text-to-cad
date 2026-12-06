import { readHostedAddress, type HostedAddress } from '@cad/core/client';
import type { ToolResult } from '../host/bridge';

/**
 * The launch/view protocol of the page the hosted service's MCP server serves (`apps/hosted`, `src/mcp/app.ts`): its
 * `cad_open` answers `{launch: {protocol, page: "viewer", surface: "agent", model, kind, browser, version}}`, `model`
 * and `browser` both the page (`<origin>/p/<id>`) of what `kind` says it is, the account's own document or a share;
 * its `cad_sync` takes `{view,
 * document, watch}` and answers `{show, revisions}`; its `cad_http` reaches the documents' and shares' reads. A launch
 * of another protocol (the computer's `cad mcp`, whose shell loads its own app) is never this page's.
 */
export const HOSTED_PROTOCOL = 1;

/** What the hosted `cad_open` tells the page to show. */
export interface HostedLaunch {
  protocol: number;
  page: 'viewer';
  surface?: string;
  /** The page, `<origin>/p/<id>`: the account's own document's or a share's, as `kind` says. */
  model: string;
  kind: 'document' | 'share';
  browser?: string;
  version?: string;
}

/** The launch an opening tool's result carries, where it is this protocol's and names a document or a share. */
export function readHostedLaunch(result: ToolResult | undefined): { launch: HostedLaunch; address: HostedAddress } | null {
  const launch = result?.structuredContent?.launch as HostedLaunch | undefined;
  if (!launch || typeof launch !== 'object' || launch.page !== 'viewer' || launch.protocol !== HOSTED_PROTOCOL) return null;
  const address = addressOf(launch.model, launch.kind);
  return address ? { launch, address } : null;
}

/** A document's or share's page, as the address of what `kind` says it is: null for anything else. */
export function addressOf(link: unknown, kind: unknown): HostedAddress | null {
  if (typeof link !== 'string') return null;
  try { return readHostedAddress(link, kind); } catch { return null; }
}
