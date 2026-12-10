// The last step of a deploy (README.md, "Deploys"): asks the deployed site for the homepage, a page as Markdown, the
// install command and the short link to it, each until it answers what the deploy should, a few seconds apart for at
// most a minute, since a new version reaches every location within moments, not at once. Exits 1, the build failing,
// when any never does.
//
//   node scripts/check-deployed.mjs      # https://www.texttocad.dev, or the origin DOCS_ORIGIN names
const origin = (process.env.DOCS_ORIGIN || 'https://www.texttocad.dev').replace(/\/+$/, '');
const TRIES = 20;
const APART_MS = 3000;

// A page's type comes from the Worker's assets, as wrangler uploaded it, with or without a character set (the page's
// own HTML names it), so only its media type is checked; the Markdown's and the install command's come from the
// site's _headers, which name it, so the whole of it is. A redirect's type is whatever Cloudflare gives its empty
// body, so it is not checked: its address is.
const CHECKS = [
  { label: 'The homepage', path: '/', status: 200, mediaType: 'text/html' },
  { label: 'A page as Markdown', path: '/docs/install.md', status: 200, type: 'text/markdown; charset=utf-8' },
  { label: 'The install command, as text', path: '/install.sh', status: 200, type: 'text/plain; charset=utf-8' },
  { label: 'The short link to it', path: '/install', status: 307, location: `${origin}/#install` },
];

function answer(reply, url) {
  const location = reply.headers.get('location');
  return {
    status: reply.status,
    type: reply.headers.get('content-type') ?? '',
    location: location === null ? '' : new URL(location, url).href,
  };
}

function expected({ status, mediaType, type, location }, got) {
  return got.status === status && (!mediaType || got.type.split(';')[0] === mediaType)
    && (!type || got.type === type) && (!location || got.location === location);
}

async function check(want) {
  const url = `${origin}${want.path}`;
  let got = 'no answer';
  for (let tried = 1; tried <= TRIES; tried += 1) {
    try {
      const reply = await fetch(url, { redirect: 'manual', signal: AbortSignal.timeout(10_000) });
      await reply.body?.cancel();
      const said = answer(reply, url);
      got = [said.status, said.type, said.location].filter(Boolean).join(' ');
      if (expected(want, said)) {
        console.log(`${want.label}: ${got}`);
        return true;
      }
    } catch (error) {
      got = error?.name ?? 'error';
    }
    if (tried < TRIES) await new Promise(resolve => setTimeout(resolve, APART_MS));
  }
  const wanted = [want.status, want.mediaType, want.type, want.location].filter(Boolean).join(' ');
  console.error(`${want.label}: expected ${wanted}, got ${got} from ${url}`);
  return false;
}

const results = [];
for (const want of CHECKS) results.push(await check(want));
process.exit(results.every(Boolean) ? 0 : 1);
