# Docs site

The documentation website (Next.js) — texttocad.dev. A @cad/core CLIENT: the
hero and example scenes render real CAD models in the browser through the
same shared runtime the viewer uses.

**PURPOSE** — the public documentation and marketing site: the homepage, and the documentation
under `/docs` ([The documentation](#the-documentation)).

**MAY DEPEND ON** — compiled `@cad/core` exports, this app's own npm dependencies, and, as it
builds, the repository's install and migration guides (`docs/`), which the documentation sets as they are. Never another
app or the running CAD server.
The root npm workspace and lockfile resolve dependencies; no source aliases
or consumer-owned declarations are required.

**DEPENDED ON BY** — nothing in the repo imports it. It is a website, not an install.
`api.texttocad.dev`, which the CAD server talks to, is its own project: [`apps/api`](../api/README.md).

Normal development, checks and deployment use existing static assets and do not
start Python; regenerating an asset is an explicit operation (the hero's GLB, and the
documentation's copy of the registry, `src/lib/docs/registry.generated.json`). The hero reads one
static GLB with core's GLB path, the viewer's, and plays its clip with core's
GLB animation runtime. It needs no FileViewer host or Python backend.

Install from the repository root with `npm ci` (or the docs-only workspace
filter), then `npm run build:docs`. Shared
package outputs are built first; production uses the same package exports as
local development.


## Build and deploy

```bash
npm ci --workspace packages/core --workspace apps/docs
npm run build --workspace @cad/core
npm --prefix apps/docs run check    # the CI gate: lint + typecheck + build
```

The site is static: `next build` exports every page and route into `out/` (`output: "export"`), and
the Cloudflare Worker `texttocad-docs` serves that folder as its assets, with no script of its own
(`wrangler.jsonc`): a page `/docs/install` is `out/docs/install.html`, and a path that is no file is
the site's own 404 page. What a server did for the site, the build writes beside the pages:

- **Redirects** are `out/_redirects` (`src/app/%5Fredirects/route.ts`): `/install` to the hero's install
  box, the earlier `/docs/reference/commands`, and the Shop's `/go/<product>` links to their stores.
- **Headers** are `out/_headers` (`src/app/%5Fheaders/route.ts`): `install.sh`, `install.ps1` and
  `install.py` as plain text kept five minutes, and the build's own scripts and styles kept for good.
- **Each page as Markdown** is written as `out/docs-md/<page>.md` (`src/app/docs-md`) and moved to its
  address, `out/docs/<page>.md`, after the build (`scripts/markdown-pages.mjs`); `/docs.md` is its own route.
  `next dev` serves them at `/docs-md/<page>.md` alone.
- **The GitHub star count** in the header and the hero is read as the site builds, so it is the deploy's;
  where GitHub does not answer, the page shows none and the build goes on. `GITHUB_TOKEN`, where it is set,
  is sent with the request; without it the request is anonymous, which GitHub allows an address 60 times an
  hour.
- **Images** are served as the files they are (`images.unoptimized`): the one `next/image`, the header's
  logo, already was, and the rest are plain `<img>` of small SVGs, PNGs and WebPs.
- **Visits** are counted by Cloudflare Web Analytics, turned on for the zone `texttocad.dev` in the Cloudflare
  dashboard (automatic setup: Cloudflare adds its beacon as it serves a page); nothing in the code counts them.

To look at the built site as Cloudflare serves it, a branch's before it merges included: `npx wrangler dev` in
`apps/docs` after the build.

## Deploys

Deployment is Cloudflare's Workers Builds, connected to this repository: nothing about it lives in GitHub, no
workflow, secret or variable. It builds the branch `release`, which only `Publish Release` writes: the release
commit, pushed with the install branches once PyPI lists the release
([Releases](../../docs/contributing/releases.md#the-docs-site)). So the site ships with a release and at no other
time, and the install command it serves always hands the agent apps to a cad that has `cad plugin install`. Each
push to `release` builds the site, deploys it with `wrangler deploy`, then checks the deployed site; a step that
fails fails the build, and Cloudflare shows it (Workers & Pages, `texttocad-docs`, Deployments, and a commit status
on GitHub). **Retry build** there on the newest build of `release` redeploys it.

The build's settings, in the dashboard (Workers & Pages, `texttocad-docs`, Settings, Build):

| Setting | Value |
| --- | --- |
| Git repository | this repository, production branch `release` |
| Root directory | `apps/docs` |
| Build watch paths | include `*` (the default): only a release moves `release` |
| Build command | `cd ../.. && npm ci --workspace packages/core --workspace apps/docs && npm run build:docs` |
| Deploy command | `npx wrangler deploy && npm run check:deployed` |
| Non-production branch builds | off |
| Build variables | `NODE_VERSION` `22`, the Node the repository's CI builds the site with (the build image's default is newer) |

The root directory is this folder, where `wrangler.jsonc` is and where both commands start. The build command
runs from the repository's root: it installs `@cad/core` and this app from the root lockfile, then
`npm run build:docs` builds `@cad/core` and this site into `out/`, the install command
(`scripts/install/`) copied in as it builds. The deploy command runs the Wrangler this workspace pins
(`devDependencies`, which the build command installed), which deploys `out/` as the Worker's assets and attaches its
custom domains, `www.texttocad.dev` and `texttocad.dev` (`wrangler.jsonc`'s `routes`), Cloudflare making their DNS
records and certificates. Then `scripts/check-deployed.mjs` asks the deployed origin (`https://www.texttocad.dev`, or
`DOCS_ORIGIN`) for the homepage, `/docs/install.md`, `/install.sh` and the `/install` redirect, each until it answers
as it should, for at most a minute. The build has no `GITHUB_TOKEN`, so the star count is read anonymously; where
GitHub refuses (its limit is per address, and the build's is shared), that release's pages show no count. A
`GITHUB_TOKEN` build secret, a token with read access to public repositories alone, would lift the limit.

The hero is one GLB, `public/hero/planetary.glb`: the planetary gear model
(`models/assemblies/src/planetary_gear_assembly/`) exported from its document by
`cad model export`, its parts, colours and its `meshCycle` motion, which the export bakes
into a clip. It is committed as a PLAIN file (never LFS: the site serves it statically
with no backend), one of the few CAD files Git holds
(`tests/python/global/test_no_cad_assets_tracked.py` lists it, with a size cap). The page
draws it in the hero's background as a faint technical drawing, each part's folds and outline
with its hidden lines removed, and plays the clip slowed to a background's pace. The site and its
checks read only that committed file;
nothing in the docs app's build or `npm run check` reads the sample corpus. Refresh it
by hand after changing the model: run its script, which prints its document id, then
`cad model export <id> apps/docs/public/hero/planetary.glb`. Preserve the `meshCycle`
clip and verify playback before committing the refreshed GLB.

## The shape of the app

```
src/app/         # routes; docs/ is the documentation, docs-md/ its pages as Markdown
src/components/  # site components incl. the CAD hero renderers; docs/ is the documentation's
src/lib/         # site utilities; docs/ is the documentation's map, sources and registry
content/         # the documentation's own pages, Markdown
public/hero/     # the hero's GLB, a plain file (never LFS)
scripts/         # loading-icon export and verification; the install scripts' copy into public/
```

## The documentation

`/docs` is the documentation: installing, the skills (a page per skill, named after it), the
reference (the `cad` command and the `cad` library), the migration guides and contributing. It is this
app's own shell, no docs framework: the sections at the left (a drawer on a phone or a tablet), the
page, and its contents at the right, in the site's tokens and primitives.

- **The map** is `src/lib/docs/nav.ts`: every page, its section and its file. A page that is not in
  the map does not exist (`dynamicParams = false`), and the sidebar, the sitemap, `/llms.txt` and the
  search all read the map.
- **One copy of everything.** A page is either a file of the repository's (`docs/install.md`,
  `docs/migrations/*.md`), set as it is, its relative links resolved to the
  site's pages or to GitHub; or a page written for the site, `content/<page>.md`: the Skills pages,
  which say for a person what the skills say to an agent, and link them. What a contributor reads
  (`AGENTS.md`, `CONTRIBUTING.md`, the package READMEs, `SECURITY.md`) the Contributing page links on
  GitHub. The site never keeps a second copy of a repository file.
- **Skills, a page a skill.** The Skills section has one page for each skill of `skills/`, named
  after it (`/docs/cad`, written in `content/skills/cad.md`): what the skill is, what it makes, how
  it works and where it stops. They are about the skills, not how-to guides. Each tile on the
  homepage (`features` in `src/lib/content.ts`) links its skill's page, or a section of it (the
  manufacturing checks are the `cad` skill's), and `tests/python/global/test_docs_site_pages.py`
  holds the pages to the skills and the tiles to the pages.
- **The contributing guides are not set.** `docs/contributing/*.md` (writing a skill, adding a
  document type or an integration, testing) are written for whoever changes the repository, an agent
  as often as a person: the Contributing page links them on GitHub.
- **The registry's copy.** The document types, their operations and the integrations are the
  library's registry (`cad.registry`): `src/lib/docs/registry.generated.json` is that table
  (`python -m cad.registry --docs > apps/docs/src/lib/docs/registry.generated.json`), held to it by
  `tests/python/packages/cad/test_registry.py`, and `src/lib/docs/registry.ts` reads it.
- **The Reference is generated.** `/docs/reference/cli` (the `cad` command) and
  `/docs/reference/library` (the `cad` library) are made as the site builds from two generated files
  of their own, a page `source` of kind `generated` in the map: `src/lib/docs/cli-reference.generated.json`,
  the command line's parser (`python -m cad_server._internal.cli_reference --docs >` it), and
  `src/lib/docs/library-reference.generated.json`, the library's public names and docstrings
  (`python -m cad._internal.reference --docs >` it), each held to its source by its test
  (`test_cli_reference.py`, `test_library_reference.py`). `src/lib/docs/reference/` turns them into
  Markdown (every command with its usage, arguments and options; every name with its signature and
  docstring, a heading id its dotted path, `#cad.step.export`), so the contents, the `.md` page, the
  search and `/llms.txt` read them as any page. Nothing on them is written by hand but each page's
  introduction and the command line's groups (`GROUPS` in `reference/cli.ts`; a command none names is
  listed under Other). `/docs/reference/commands`, the earlier page, redirects to the command's.
- **Markdown, not MDX** (`src/lib/docs/source.ts`, `src/components/docs/markdown.tsx`): a repository
  file says `<state>` and `{...}` as text. A page of `content/` has a front matter of `title` and
  `description` and no `#` heading; it links another page as `/docs/<page>`, a file of the repository
  as `repo:<path from the root>` and anything else by its full URL. `> [!NOTE]` is a callout. Fenced
  code is highlighted as the site builds (Shiki), never in the browser.
- **Files are read on the server, as the site builds.** Every route of the documentation is static.
  Only server components and route handlers read files; a client module (`"use client"`) never
  reaches a Node module, which `scripts/test/check-dependencies.mjs` holds.
- **The build is the link check.** A page with no file, a `/docs` link that is no page, an anchor
  that is no heading of its page and a repository path that does not exist each fail `next build`,
  so `npm run check` fails on them. The `repo:` links are also checked by the policy test above, since
  a rename elsewhere in the tree does not run the site's build.
- **Search** is an index the site builds, `/docs/search.json` (every page cut at its headings), fetched
  when the dialog first opens (the button, `/`, or Ctrl or Command with K) and searched in the
  browser: no service, nothing sent.
- **A live model** on a page (`docModels` in the map; `src/components/docs/model-embed.tsx`): a GLB of
  `public/`, read and lit by core as the viewer reads any GLB, its parts in their colours, its clip
  playing, turned by dragging. Today that is the hero's planetary gear, on the `cad` page: no new CAD file. It loads when it scrolls into view, three.js with it, plays only on
  screen in a visible tab and holds still for reduced motion. Another model is another small GLB,
  committed as the hero's is (a plain file, listed in `test_no_cad_assets_tracked.py` with a size cap).
- **For agents**, every page is also Markdown at `/docs/<page>.md` (`/docs.md` for `/docs`), its links
  absolute, and `/llms.txt` lists them all.

To add a page: write `content/<section>/<page>.md`, add it to the map, and run `npm run check`.
To show another file of the repository: add it to the map with `repo(...)`; its first `#` heading is
its title.

## Brand and loading icon

The header always shows the C mark (`public/brand/logo-c.svg`) and the name, text-to-cad, at its
left, one link home, and favicons use C, both with soft relief shading.
The homepage hero builds the TEXTTOCAD wordmark in with its animated SVG (sketch, extrude, cut,
chamfer, render), and the repository README shows the same animated SVG. `/icon` plays each
mark's build, with Replay, and provides downloadable C, CAD, TEXTTOCAD and stacked TEXT TO CAD
SVGs, PNGs and animated SVGs, followed by the original animated loading-icon playground.
`LogoBuild` (`src/components/logo-build.tsx`) shows a build: a plain `<img>`, since the animation
is the SVG's own SMIL, inside a `<picture>` whose reduced-motion source is the static mark. The
original mesh and animation stay unchanged (the viewer no longer draws a loading mark: the playground is this site's alone).

The source vectors are committed in `public/brand/`. After editing them, run
`node scripts/brand/export-logos.mjs` from the repository root to refresh PNGs,
favicons and app copies. See [the export instructions](../../scripts/brand/README.md).
Artwork authoring stays local; ordinary builds use the committed assets.

The loading-icon playground retains play/pause, speed, five palettes, drag to
rotate, zoom, and PNG/GLB downloads. It starts paused for reduced motion.
Its source remains here:

- `src/lib/icon/model.mjs`: the Three.js mesh and animation generator.
- `src/lib/icon/stage.mjs`: camera, palettes and studio lighting.
- `src/components/icon-playground.tsx`: preview and PNG render.
- `scripts/icon/`: GLB export and geometry/animation verification.
- `public/icon/icon.glb`: generated before dev/build, ignored by Git.

The mesh has an icosahedral hub and twenty triangular prongs with flush roots
and rigid crowns. The GLB carries ten contraction cycles and a complete orbit;
at 4× playback these take two seconds and twenty seconds respectively.

```bash
npm --prefix apps/docs run icon:generate
npm --prefix apps/docs run icon:verify
```

`npm run check` also generates and verifies the GLB, checking closed meshes,
face winding, flush roots, rigid crowns, endpoints and the orbit loop.

## Visual system

The site uses shadcn's neutral light surfaces and the viewer's charcoal dark
surfaces, system sans-serif type, and the same 0.625rem radius scale. Blue primary
actions use muted shades of the logo's pastel blue through shadcn semantic
tokens: #2c7197 in light mode and #30779d in dark mode, with #f5fbff labels.
Text contrast is 5.14:1 and 4.73:1 respectively; the solid darker hover shades
also exceed 4.5:1. Focus rings use a deeper brand blue on white and the logo's
pale highlight on charcoal. Every Copy is a plain icon button, and each icon button has a tooltip.
Every button shows a pointer. Every section title
shares one heading scale. Each section title links to its
own anchor (`#features`), as GitHub's headings do, so following it puts
that address in the bar. The header is bare: at the left the C mark and "text-to-cad" set as a
title (semibold), one link home, on every size and always shown; at the right Docs (the
documentation, the header's one link into the site) and GitHub with its star count, the two at one
size and weight (text-sm, medium). It has no version, no
section links, no burger, no Discord link and no theme toggle: the site follows the system's light
or dark theme, on load and as it changes (`layout.tsx`'s theme script sets the `.dark` class).

The hero is the whole first screen under the header, at least the small viewport height less the
header's (`min-h-[calc(100svh-3.5rem)]`), so the agents show above the fold on a phone too, and
Features begin after the first scroll. On a short screen its gaps, the wordmark, the tagline and the
agents' logos shrink with the height, so all of it still fits down to a 600-pixel-tall window.
The text is centred across it and anchored high, under a gap that grows with the screen's height
(at most 8rem), so a tall screen's spare height gathers between the install box and the agents,
where the gear's corner turns. In it: the TEXTTOCAD wordmark at full size (up to
800px), the tagline, then the calls to action, the site's own outline Buttons at one neutral style (GitHub with a divider and its
star count, Join Discord: the documentation is the header's Docs, never a button here; `src/components/hero-section.tsx`, the links and the star count from
`src/lib/github.ts`, which the header shares). Then the one-line install box, which is the page's
Install and carries its stable address, `#install` (`src/components/install-box.tsx`: the ONE-LINE
INSTALL label, a macOS / Linux | Windows toggle over `installCommands`, the command with Copy; a
Windows browser has Windows preselected), with nothing under it: what the command does
(`installSummary`) and the link to installing by hand, app by app, updating and removing, the repository's
`docs/install.md` (`manualInstall`), are in the README's Quickstart and `/llms.txt`, not on the
homepage. Behind them the planetary gear turns (`src/components/hero-gear.tsx`, drawn by
`hero-gear-renderer.ts`): a faint line drawing seen from above at 45 degrees, its centre on the
bottom-right corner of the space above the agents, so the right edge and the agents cut it off.
Its ring's radius is a share of that space's height (on a phone, of its width: a corner arc behind
the lower half), and never so large that its outline reaches the wordmark's or the tagline's
corner (`data-gear-clear`). It fades out above the agents (`.hero-backdrop` in `globals.css`). It
is decoration (hidden from assistive technology, never under the pointer or in
the tab order), loads after the page has loaded and the browser is idle, so the text paints first,
and not at all for Save-Data; it fades in, turns only while on screen in a visible tab, holds still
for reduced motion, and draws at most 1.5 device pixels per CSS pixel. At the foot of the screen a
small uppercase label, WORKS WITH THESE AGENTS, over the agents' logos (no section title): the logos,
each with its name beneath, drifting sideways (resting under a mouse, a finger or the focus, and
off screen) and moved by a trackpad's sideways swipe, Shift with the wheel, a drag, a swipe or the
arrow keys, while a vertical wheel over it scrolls the page (`AgentCarousel`). The agents are the
apps `docs/install.md` lists, and no other (`agents`), skills.sh's logo set in `public/agents/` with Grok's glyph from Lobe
Icons (MIT) in the same tile, an app with no logo there its initials in the text colour, each tile a luminance mask over the text colour, so its black square
vanishes into the page (no blend mode: iOS Safari never blends a scroller's contents with the page). The logos are not
links, and nothing follows them in the hero: under their names as much room as the label has over
their glyphs, so the strip closes the first screen evenly. Then Features (below). The homepage has no
Install section and no telemetry note, and the site keeps no per-app install of its own (the
documentation shows the repository's `docs/install.md` as it is, at `/docs/install`): the privacy policy, linked
from the footer and from `/llms.txt`, says what is sent and how to turn it off. Community follows
Features (`community`, the README's Community item for item and word for word): its intro, then
a bullet for each project built on top of text-to-cad or that text-to-cad uses: its name, what it
is and its links side by side (its website, its repository). Contributing closes
the page (`contributing`, the README's Contributing in substance): its intro, then each way to take
part, bugs and plugin requests, questions and ideas, and code, skills and models, with
its links. The footer links the privacy policy and the terms of service, then Made by @earthtojake.
Explanatory
text fill the content width. Command text remains monospace.

The homepage and the repository README share their structure and are changed
together: the install commands, what they
do, the link to installing by hand, the apps it installs in, the features, Community and Contributing.
Updating and removing are on `docs/install.md`, with each app's own commands, which the README links and
the site shows at `/docs/install`, and
the telemetry in full is the privacy policy. The site has the hero and the agents carousel. The page's copy lives in
`src/lib/content.ts`, which `/llms.txt`
(`src/app/llms.txt/route.ts`, the homepage as markdown for agents) renders too.
`/install` redirects to the hero's install box (`/#install`, `src/app/%5Fredirects/route.ts`): the stable address
of the install instructions.
`tests/python/global/test_plugin_manifests.py` holds the description, the install
commands, what they do and the link to installing by hand to one text, and holds the `#install`
anchor to the hero. The unboxed
wordmark and one prominent tagline, centred, sit above the two calls to action and the install box,
over the turning gear. “100% open source and free.” follows
“Design physical products with AI.” in blue, using a lighter brand shade on dark
surfaces. The app owns
its tokens and primitives in `src/app/globals.css` and `src/components/ui/`,
without importing another app or the CAD UI package. Keep the palette aligned
with `packages/ui/src/styles/tokens.css` when the viewer's base theme changes.


## Features

The homepage's Features are the README's, item for item and word for word (`features` and
`featuresIntro` in `src/lib/content.ts`; `test_plugin_manifests.py` holds the two lists to one text,
and every skill's folder to a feature that links it). Each feature is a tile
(`src/components/feature-grid.tsx`): a line drawing of the file it makes over that file's name, in
a caption bar, then its name, linking to its page in the documentation's Skills (`page`; the README links
the skill, `path`), and what it does.
The drawings (`src/components/feature-art.tsx`) are inline SVG in the site's tokens, so they follow
the light and dark themes: the part in the foreground, construction in the muted ink, what the
feature adds in the brand blue, a check's finding in the destructive red. Two parts run through
them, the bracket the Parts tile's script models (and the drawing, the viewer, the flat pattern and
the SendCutSend check show) and the housing the checks and the printer take. Each drawing draws itself
in once, as its tile first scrolls into view (`features-reveal.tsx` and the `feature-*` rules in
`globals.css`); the server's page has them drawn, so without scripts, for reduced motion, or for a tile
already on screen, nothing moves. No image file: nothing to regenerate, nothing heavy.

The grid is two columns from a tablet up and one on a phone, one tile per feature in `features`'s
order (six: three rows of two). A new feature is an entry in `features` and in the README's list and
a drawing in `feature-art.tsx`.

## Social previews

`public/social-preview-products.png` is the static share image, paired with
`public/social-preview-products.mp4`: a 12-second, 1200×630 recording of the
animated TEXTTOCAD SVG and the planetary GLB's existing `meshCycle` clip
at half speed. The recording uses the real exported model at `public/hero/planetary.glb`.
The composition uses a large animated wordmark, the byline “Design physical
products with AI.”, the blue subtitle “100% open source and free.”, and an enlarged
gear assembly. Both text blocks use the same font size. A smooth caret-led mask
reveals the typeset lines at 60 fps, preserving kerning. The byline begins at
2.35 seconds and finishes at 3.35; after a 0.2-second pause, the subtitle begins
at 3.55 and finishes at 4.42. The caret fades between lines and disappears when
finished. The gears fade and scale in over 0.65 seconds from the byline's start,
during the SVG's build animation. `[[ texttocad.dev ]]` sits in the bottom-left
corner at 25px, with the two text blocks raised to balance the space. It reveals
from 4.62 to 5.22 seconds, 0.2 seconds after the subtitle finishes, with a matching
caret. There are no format labels.
It is made for link previews rather than captured from the homepage.

`src/app/layout.tsx` declares the image fallback and the direct MP4 through
Open Graph video metadata. Video playback depends on the receiving client;
the X card remains a large-image card. Keep the MP4 below the repository's
5 MiB file limit, use H.264/yuv420p with fast-start metadata, and preserve the
image fallback. Rename preview assets when replacing them so social caches
can fetch the new versions; update the structured-data image in `src/app/page.tsx`
as well.

## api.texttocad.dev

The version feed and the telemetry receiver are their own Cloudflare Worker:
[`apps/api/README.md`](../api/README.md). This site's part is the privacy policy
(`src/app/privacy-policy/page.tsx`), which describes every event the receiver passes
on: a new field is a change to it in the same PR.
