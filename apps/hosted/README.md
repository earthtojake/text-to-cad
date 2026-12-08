# Hosted

`cad.fun`, the hosted service: the account that keeps the files `cad push` publishes, its viewer page and its MCP
server. What it does and how is [docs/design/hosted.md](../../docs/design/hosted.md); this page is how to work on it.

Two parts, each in a folder of its own:

- `aws/`: the service on AWS, a Python function behind CloudFront with S3 and DynamoDB, its stack and its site's
  build. How to work on it and deploy it: [aws/README.md](aws/README.md).
- `site/`: the service's front pages, its own words and drawing whatever serves them: the landing page and the install
  guide rendered from the docs site's components, the terms, the privacy policy and the acceptable use rules, the
  frame they are shown in (header, footer, palette) and the logo's files. `aws/site.mjs` writes them into the site a
  stage's deploy puts in its bucket.

**MAY DEPEND ON** — for `site/`: the docs site's components, styles and agents' pictures (`apps/docs/src/cad-fun/`,
`apps/docs/src/components/`, `apps/docs/public/agents/`), rendered with the docs workspace's React and Tailwind; the
install guide's routes (`docs/install.md`), which the guide to connecting an agent is made from
(`apps/docs/src/cad-fun/connect-guide.ts`, its shape and reader `@cad/core/connect`'s, taken from source); the
project's palette (`packages/ui/src/styles/palette.css`), which every page wears; and the logo's letters
(`models/branding/src/profiles.json`). The render and its tests need the `apps/docs` workspace installed beside this
one. For `aws/`: what [aws/README.md](aws/README.md) names.

**DEPENDED ON BY** — nothing in the repo imports it.

```
site/
  render.mjs                # the landing page and the install guide rendered from the docs site's components, their
                            # stylesheet and script, and the guide they show; --palette writes pages/palette.ts
  render.test.mjs           # what they say, link and carry; the palette the service's pages wear is the project's
  pages/                    # the service's own pages: the frame (page.ts), the logo (logo.ts), the palette written
                            # out (palette.ts), the terms and the privacy policy (legal.ts), the rules (rules.ts),
                            # the report form (report.ts)
  legal/                    # the terms' and the privacy policy's text, and the facts they are filled in from
  brand/                    # the logo's files and generate.mjs, which draws them (brand/README.md)
aws/                        # the service on AWS (aws/README.md)
ABUSE.md                    # how abuse is handled: reports, takedowns, suspensions, the operator's commands
```

## Tests

```bash
npm ci --workspace apps/docs --workspace apps/hosted   # once
scripts/test/test-hosted.sh                            # all of it, as CI's hosted job runs it
node apps/hosted/site/brand/generate.mjs --check       # the logo's files are what generate.mjs draws
npm --prefix apps/hosted run typecheck                 # the pages' types
npm --prefix apps/hosted test                          # the front pages and the site's build (node --test)
```

After a change to the palette, `node apps/hosted/site/render.mjs --palette` writes `site/pages/palette.ts` again
(`render.test.mjs` fails until it does); after a change to the logo's drawing, `node apps/hosted/site/brand/generate.mjs`
writes its files again.
