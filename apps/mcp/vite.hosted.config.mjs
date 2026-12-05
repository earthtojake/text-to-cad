import { cadAppConfig } from './vite.config.mjs';

// The CAD app the hosted service's MCP server serves (src/hosted.tsx, through hosted.html): one module, dist/hosted/app.js,
// which the same shell the computer's `cad mcp` serves (dist/shell.html) loads through `cad_http` (`GET /app`). It is
// not part of the computer's app or the wheel: apps/hosted's build copies it into the Worker's assets.
export default cadAppConfig({ page: 'hosted.html', outDir: 'dist/hosted' });
