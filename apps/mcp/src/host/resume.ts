import type { Bridge, ToolResult } from './bridge';
import { appCapability } from './capability';
import { readLaunch, type Launch } from './server';

/** The page's tool that issues its launch again (`cad/_mcp/server.py`'s `_tool_cad_resume`; the hosted server's too). */
export const RESUME_TOOL = 'cad_resume';
// As long as a call may take that finds its server still starting.
const RESUME_TIMEOUT_MS = 60_000;

/** A launch issued again: the launch, the result that carried it, and the capability in its UI-only metadata. */
export interface Resumed { launch: Launch; result: ToolResult; capability: string }

/**
 * This view's launch, issued again by CAD's server, asked by the page itself through its host. A chat app keeps the
 * result that opened a view and hands it to the view again each time it draws that conversation; the server it then
 * reaches may refuse the capability that result carried (an earlier release launched it, whose key was its process's
 * own) or speak another protocol than the launch. The shell loads this server's app whatever the result carried, so
 * this page asks: it says what its launch said (`page`, `model`, `surface`) and starts on the answer as it starts on a
 * launch, with the capability and what the page starts on in its UI-only metadata. No agent and no person is asked,
 * and the host mounts nothing on it: the tool names no page.
 *
 * Null where none comes, and the view then says why it cannot connect: the host refused the call or it timed out,
 * the server refused it, or the answer carried no launch or no capability (a host that hands no metadata).
 */
export async function resume(bridge: Pick<Bridge, 'callTool'>, launch: Pick<Launch, 'page' | 'model' | 'surface'>): Promise<Resumed | null> {
  let result: ToolResult;
  try {
    result = await bridge.callTool(RESUME_TOOL, { page: launch.page, model: launch.model ?? null,
      ...(launch.surface ? { surface: launch.surface } : {}) }, { timeoutMs: RESUME_TIMEOUT_MS });
  } catch {
    return null;
  }
  const fresh = result?.isError ? null : readLaunch(result);
  const capability = appCapability(result);
  return fresh && capability ? { launch: fresh, result, capability } : null;
}
