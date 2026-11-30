import type { ToolResult } from './bridge';

/** Where CAD's server puts the page's capability (`cad_server/mcp/server.py`'s `_APP_TOKEN_META`). */
export const CAPABILITY_META = 'dev.texttocad/httpToken';

/**
 * The capability every one of this page's calls carries (`host/server.ts`), as its host handed it over
 * in the launch's own result metadata (`_meta`), which the model never reads. Null where it carries
 * none: the page then says it cannot connect (`Connection.tsx`).
 */
export function appCapability(result: Pick<ToolResult, '_meta'> | undefined): string | null {
  const meta = result?._meta;
  const token = meta && typeof meta === 'object' ? (meta as Record<string, unknown>)[CAPABILITY_META] : undefined;
  return typeof token === 'string' && token ? token : null;
}
