// /_headers: the headers the Worker's static assets add to some of the site's files (apps/docs/README.md,
// "Build and deploy"), never served as a file.
export const dynamic = "force-static";

const rules: [path: string, headers: Record<string, string>][] = [
  // texttocad.dev/install.sh and /install.ps1: the one-line installer, and /install.py, the program both download
  // from beside themselves, copied into public/ from scripts/install/ as the site builds
  // (scripts/install-scripts.mjs). Plain text, so `irm` hands PowerShell a string and a browser shows the script;
  // kept five minutes, so a release reaches everyone soon after it deploys.
  ...["/install.sh", "/install.ps1", "/install.py"].map(
    (path): [string, Record<string, string>] => [
      path,
      { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "public, max-age=300" },
    ],
  ),
  // Every page as Markdown (/docs/<page>.md) and every text file (llms.txt, robots.txt): the Worker's assets name a
  // file's type without its character set, and a browser shown text with none reads it as its own default. The
  // site's HTML says its own (`<meta charset>`).
  ["/*.md", { "Content-Type": "text/markdown; charset=utf-8" }],
  ["/*.txt", { "Content-Type": "text/plain; charset=utf-8" }],
  // The build's scripts and styles, named by their content: a changed file is a new name.
  ["/_next/static/*", { "Cache-Control": "public, max-age=31536000, immutable" }],
];

export function GET() {
  const text = rules
    .map(([path, headers]) => [path, ...Object.entries(headers).map(([name, value]) => `  ${name}: ${value}`)].join("\n"))
    .join("\n");
  return new Response(`${text}\n`, { headers: { "content-type": "text/plain; charset=utf-8" } });
}
