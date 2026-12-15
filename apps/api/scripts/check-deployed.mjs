// The last step of a deploy (README.md, "Build and deploy"): asks the deployed API its health, the version feed's two
// addresses and the notices, each until it answers 200, a few seconds apart for at most a minute, since a new version
// reaches every location within moments, not at once. Exits 1, the build failing, when any never does: health
// answers 503 while a PostHog setting is missing or refused, and the feed while PyPI cannot be read.
//
//   node scripts/check-deployed.mjs [origin]      # https://api.texttocad.dev by default
const origin = process.argv[2] ?? 'https://api.texttocad.dev';
const PATHS = ['/v1/health', '/v1/releases', '/v1/versions', '/v1/notices'];
const TRIES = 20;
const APART_MS = 3000;

async function check(path) {
  let got = 'no answer';
  for (let tried = 1; tried <= TRIES; tried += 1) {
    try {
      const reply = await fetch(`${origin}${path}`, { signal: AbortSignal.timeout(10_000) });
      if (reply.status === 200) {
        console.log(`${path}: 200`);
        return true;
      }
      got = `${reply.status} ${(await reply.text()).slice(0, 200)}`;
    } catch (error) {
      got = error?.name ?? 'error';
    }
    if (tried < TRIES) await new Promise(resolve => setTimeout(resolve, APART_MS));
  }
  console.error(`${path}: expected 200, got ${got}`);
  return false;
}

const results = [];
for (const path of PATHS) results.push(await check(path));
process.exit(results.every(Boolean) ? 0 : 1);
