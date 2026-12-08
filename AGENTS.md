# AGENTS.md

text-to-cad is a set of CAD skills for AI agents and the `cad` program they drive. Installing it
rather than developing it? Follow the Quickstart in [README.md](README.md).

This file is the index: what is where, the rules that hold everywhere, and which one document to read
before a change. Keep it that short. Detail belongs in the document a row below points at.

## What is where

| Path | What it is |
|---|---|
| `skills/` | The product: eight agent skills, each a `SKILL.md` and its references. They ship in the plugin as they are |
| `packages/cad/` | The one Python distribution, `cad`: the library (`src/cad`, its engine in `_engine`), and in private packages of `cad` by role: the `cad` command (`_cli`), the viewer service (`_viewer`), the CAD app (`_mcp`, the side agent apps start over stdio in `_mcp/stdio`), the plugin's install in the agent apps (`_plugin`), cad's own update (`_update`) and the rest; `src/cad_server` holds only the forwarders earlier releases run |
| `packages/libcad/` | libcad: the C++ core on OCCT that reads a kernel file, built into the page's WebAssembly modules and a native library the Python package `cad._libcad` loads; each of cad's wheels carries both, for its platform (no distribution of its own); its `VERSION` names OCCT's release |
| `packages/aliases/` | The distribution's earlier names (`cad-server`, `cad-mcp`, `cadgen`): wheels of metadata that require `cad` |
| `packages/core/`, `packages/ui/` | Shared JavaScript: `@cad/core` (no React) and `@cad/ui` (the viewer's components) |
| `apps/web/` | The viewer's React client, which the viewer serves |
| `apps/mcp/` | The CAD app the Codex app shows as tabs |
| `apps/docs/`, `apps/api/` | The site, texttocad.dev (the homepage, and the documentation under `/docs`: a page per skill, the references generated from the code, and `docs/`'s install and migration guides shown as they are), and `api.texttocad.dev` (the version feed, analytics and a failed install's one report) |
| `apps/share/` | The earlier share service: a Cloudflare Worker that kept a shared document's files (the file and its assets, and a model's source), encrypted, for 7 days, and served the viewer that opens them and the files as a zip; `apps/hosted`'s tests hold its zips to this Worker's. `cad push` and `cad clone` speak `apps/hosted` |
| `apps/hosted/` | `cad-fun`, the hosted service: the Cloudflare Worker for accounts, their files, builds and shares on `cad.fun` and the remote MCP server on `mcp.cad.fun`; built so far: its router, names, bindings and tables; signing in (GitHub, Google, an email code), sessions, the OAuth authorization server with the device flow `cad login` speaks, personal tokens, and the account, read and deleted; an account's files, uploads and shares, and the viewer's pages of a document and a share; its machine (the image, its runner, the queue and meter), builds, reads and export links; a share cloned; and the MCP server, its tools (the verb tools from the catalogue's copy), views and tasks for long builds; its Terms of Use and Privacy Policy; reports, its acceptable use page, and takedowns and suspensions by its operator; and its deploy, to staging or production, by `Deploy Hosted` ([docs/design/hosted.md](docs/design/hosted.md)); beside it, `apps/hosted/aws`, the service on AWS in Python that replaces it, the local viewer service's API over S3, DynamoDB and Lambda behind CloudFront, built so far: its storage, its API function's first routes, sign-in and the account, its event socket, its stack and its deploy ([apps/hosted/aws](apps/hosted/aws/README.md)) |
| `models/` | Sample models, built by hand; no test reads what they build |
| `scripts/` | Durable repo commands, by purpose: `test/`, `bundle/`, `release/`, `install/`, `bench/` |
| `tests/` | Every test suite, grouped by what it tests; `tests/python/global/` holds the policy tests |
| `.claude-plugin/` and the other `.*-plugin/` folders, `codex.mcp.json`, `gemini-extension.json` | Plugin manifests: the repository root is the plugin |
| `VERSION` | The one release version; everything else is stamped from it (`packages/libcad/VERSION` is OCCT's release, no distribution's) |

## Read before you change

Read the one document for what you are changing, then the link it gives you. Not the tree.

| Changing | Read first |
|---|---|
| A skill | [Writing a skill](docs/contributing/writing-a-skill.md) |
| The library, the viewer or the `cad` command | [The design laws](docs/design/laws.md#the-design-laws), then the mechanism: the [design pages](docs/design/README.md) (an index: read the one page it points you to; its first table is the words), the [viewer and the command](docs/design/viewer-service.md) or the [CAD app's stdio side](docs/design/mcp.md) |
| A document type or an integration | [Adding a document type](docs/contributing/adding-a-document-type.md), [adding an integration](docs/contributing/adding-an-integration.md) |
| An environment variable | Prefer not to add one: an option carries one call's input and a setting a person's choice. A variable is for what a process must know before it starts |
| The viewer or shared JS | [apps/web](apps/web/README.md), [packages/ui](packages/ui/README.md) (its [design system](packages/ui/docs/design-system.md) binds the tokens, the two scales, the components and touch; its [viewer layout](packages/ui/docs/viewer-ux.md), what goes where and why, and the patterns), [packages/core](packages/core/README.md) |
| The CAD app | [apps/mcp](apps/mcp/README.md) |
| The docs site or the API | [apps/docs](apps/docs/README.md), [apps/api](apps/api/README.md) |
| The share service | [apps/share](apps/share/README.md) |
| The hosted service | [apps/hosted](apps/hosted/README.md), then [its design page](docs/design/hosted.md) |
| A test or a CI job | [Testing](docs/contributing/testing.md) |
| Install, update or plugin distribution, an agent app's row | [Decisions](docs/contributing/decisions.md), [docs/install.md](docs/install.md); for an app, [Test In Agent Apps](CONTRIBUTING.md#test-in-agent-apps) |
| A release, a version, the install branches | [Releases](docs/contributing/releases.md) |
| libcad: the core on OCCT, its modules, its library, how cad's wheels carry it | [packages/libcad](packages/libcad/README.md) |
| A script | [scripts/README.md](scripts/README.md) |
| A sample model | [models/README.md](models/README.md) |
| The trust boundary | [SECURITY.md](SECURITY.md) |
| Your checkout: setup, worktrees, testing in agent apps | [CONTRIBUTING.md](CONTRIBUTING.md) |

## Rules that hold everywhere

**Branches and releases**

- Branch from `main` and open pull requests against it; never push `main`. Never commit to `latest`,
  `claude-plugin` or `codex-plugin`: a release writes them.
- A pull request that changes `VERSION` is a release, and merging it ships it to every computer. Never
  bump it during other work, never pick the bump yourself (ask: patch, minor or major), and merge a
  release only on the user's explicit word. Never hand-edit a stamped version.
- A `cad` command or option the skills used is replaced, not kept: its old spelling answers in one line
  with the new one. A library spelling keeps working, with a warning, for at least one minor release.
  Nothing another program calls (an installer, an earlier release's updater, an agent app's launch) is
  removed before its replacement ships. A breaking change comes with a migration guide.

**Skills**

- A skill teaches a tool and how to check work done with it, and stays short: a line is added only
  for something an agent got wrong without it, with the evidence in the pull request. A rewrite of a
  skill, or a change of its method, is tested A/B and audited against the text it replaced; an
  ordinary edit is not.
- A skill's Setup block, its `name` and `description`, and any line on what the agent does not do on
  a person's behalf change only with a person's explicit approval.
- A skill runs plain `cad` commands with no version, installs nothing, ships no scripts and imports no
  other skill.
- Claude Code, Codex and Cursor are first-class: a change to the skills, the plugin, the viewer or the
  CAD app keeps all three working.

**Code**

- No superficial wrappers (law 28): add a helper or a command only where something is missing without
  it. What a tool already does is used as the tool's own.
- cad names agent apps, skills and the plugin in one place, `cad/_plugin/`, reached only by
  `cad plugin`; nothing else in cad names them or imports it, and cad carries no skill.
  `scripts/install/install.py` knows no app.
- Markdown inside `packages/cad` refers to nothing outside that package (law 13).
- `packages/core` has no React; apps never import each other, and shared packages never import apps.
- The Python floor is `requires-python` in `packages/cad/pyproject.toml` and nowhere else.
- Where a law or a guide does not fit what you are adding, do not force it: say which and why in the
  change, and amend it there.

**Tests**

- Every test runs in CI; one that no job runs is wired in or deleted. No manual-only gates.
- A test makes its own fixtures in a temporary folder with its own viewer. It never reads `models/`, but a
  policy test may read a source file tracked there.
- Test a contract once, at the cheapest level that exercises the real path. Await the condition,
  never a fixed sleep. A flaky test is fixed or deleted, never retried.
- Benchmarks under `scripts/bench/` are run by hand, and their output is never committed.

**The tree**

- Git holds source only: no CAD or mesh files, no built runtime (`_static/` is built by
  `scripts/bundle/bundle.sh`), no symlinks, no Git LFS, no file over 5 MiB
  ([why, and what holds each](CONTRIBUTING.md#git-hygiene)).
- Installs work from `main`: every manifest and MCP config stays at the repository root, and nothing
  on `main` points an installer at another branch
  ([the install branches](docs/contributing/releases.md#the-install-branches)).
- `scripts/` is for durable commands; one-off helpers go in `tmp/`.
- The README and the docs site's homepage share their structure and copy: change them together. The
  site shows `docs/install.md` and the migration guides as they are and never keeps a copy.
- Keep documents current in the change that makes them stale, and keep them short.

## Working here

```bash
uv sync                      # the Python environment, from uv.lock
npm ci                       # the JavaScript workspaces
scripts/bundle/bundle.sh     # the pages the viewer serves, its own and the CAD app's (needed to open a model's page)
```

Run a viewer of your own, never one you did not start, with these set in every command:

```bash
export CAD_RUNTIME_DIR=$PWD/tmp/cad/runtime CAD_STATE_DIR=$PWD/tmp/cad/state \
       CAD_CACHE_DIR=$PWD/tmp/cad/cache CAD_UPDATE_CHECK=0
```

In a worktree, use the skills under that worktree's `skills/`, not ones installed from another checkout.

## Checks

Run the smallest check that covers the change, then the broader one before hand-off.

| Changed | Run |
|---|---|
| Anything, before the first push | `scripts/test/test-global.sh` (policy tests, under a minute) |
| Python | `scripts/test/test-python.sh <test files>`; `--select packages\|viewer\|skills\|all` for a suite |
| Shared JS or the viewer | `npm run build:packages`, then `scripts/test/test-js.sh --select core\|ui\|web\|mcp\|all` |
| What the bundlers consume | `scripts/bundle/bundle.sh --check` |
| The docs site, the API, the share service | `npm --prefix apps/docs run check`, `npm --prefix apps/api test` and `run test:worker`, `npm --prefix apps/share test` |
| The hosted service | `scripts/test/test-hosted.sh` (after `npm ci`) |
| A skill's behaviour | `scripts/bench/skill_ab.py` ([Writing a skill](docs/contributing/writing-a-skill.md#test-a-large-change-ab)) |
| The JS, API, share, hosted, Python and policy suites in one run | `scripts/test/test.sh` (CI runs more: [Testing](docs/contributing/testing.md#ci)) |

CI runs one job per concern, only where a change reaches it; `main` requires the single check `CI`.
