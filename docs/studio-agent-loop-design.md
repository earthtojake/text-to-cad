# Studio agent loop

Status: implemented in this branch. The viewer (`apps/web`) gains a chat panel whose
agent loop runs server-side through the engine's existing `/api/v1` surface. This
document is the design of record for that change; the code is in
`packages/cad/src/cad_server/viewer/studio.py` and `apps/web/src/studio/`.

## Why server-side, and what "in-browser" means here

The brief asks for an in-browser agent loop. The loop *lives* in the browser in
the sense that matters to the person: the chat panel, project switching and file
selection are browser UI, and a tool result that opens a document navigates the
page to `/<id>`. The LLM round-trip itself runs on the engine, for three
reasons grounded in this repo:

- The engine already owns the Host check, the token/session gates and the
  cross-site POST guard (`cad_server/viewer/engine_app.py`,
  `cad_server/viewer/http_app.py`). A browser-side LLM call would bypass all of
  them and put the API key in page JavaScript, visible to any script the page
  loads.
- The tools reuse the engine's document APIs in process
  (`CadApp.documents`, `CadApp.envelope`) instead of shelling out to `cad`.
- The studio loop is the one sanctioned exception to the viewer's read-only
  law: its write tools are project-scoped and run through `cad run` (see
  Security). The viewer itself still never changes a design directly.

## Architecture

```
Browser (apps/web/src/studio/ + @cad/ui/src/studio/)
  ProjectsSection on the home, StudioChatWindow in project mode; LLM config
  in the existing Settings dialog's Studio section
    -> fetch /api/v1/studio/*  (same-origin; x-cad-viewer on mutations)
Engine (cad_server/viewer/http_app.py, _api -> _studio)
  -> StudioStore (JSON files under <state>/studio/, behind a small interface)
  -> LlmConfig (validated; non-secret fields persisted, apiKey encrypted
     at rest in llm.json as apiKeyCiphertext)
  -> AgentLoop -> OpenAICompatibleClient (urllib, stdlib only)
               -> ToolRegistry (project-scoped reads and writes over
                  CadApp, the project's script directory and `cad run`)
```

No new process for the LLM call, and no CAD kernel import in the server
process: builds go through `cad run` in a subprocess, which the engine
daemon serves in its own worker processes. The LLM endpoint is user-supplied
at runtime; nothing in code names a vendor, host or model id.

## Data model

All ids are `uuid4` hex strings generated server-side. Timestamps are epoch
seconds (floats), matching `recents.py`.

- **Project** — `{id, name, files: string[], created, updated}`.
  `files` is the project's CAD file list: absolute paths and/or document ids
  as the person picked them. A chat may touch only these.
- **Chat** — `{id, projectId, title, created, updated}`. Belongs to exactly
  one project; deleting a project deletes its chats and their messages.
- **Message** — `{id, chatId, role, content, toolCalls?, toolCallId?,
  created}`. Roles: `user`, `assistant`, `tool`, `system`. Assistant messages
  that requested tools carry `toolCalls` (OpenAI `tool_calls` shape);
  `tool` messages carry the result for `toolCallId`. History is replayed
  verbatim to the LLM, so what the model saw is reconstructable from storage.
- **LLM config** — `{baseURL, model, temperature?, maxTokens?}` persisted;
  `apiKey` persisted only as Fernet ciphertext (`apiKeyCiphertext`).
  `GET` answers the persisted non-secret fields plus `hasApiKey: boolean`,
  never the key or the ciphertext.

## Storage choice: JSON files, not SQLite

Chosen: one JSON file per project and per chat (messages inside the chat
file), under `<state>/studio/` — the engine state dir (`CAD_STATE_DIR`,
`cad.engine.places.state_dir`), the same place `settings.json` and Recents
live. Writes go through `cad._internal.atomic_replace.write_bytes_atomic`
under a process lock, exactly as `settings.update_section` does.

Justification:

- **Scale and shape.** Single user, local engine, tens of projects/chats at
  most, small documents. JSON files are the repo's existing pattern for this
  tier (`settings.json`, per-document `document.json` in the registry).
- **No new dependency or migration surface.** SQLite would add schema
  versioning, connection/locking discipline and a binary file that is harder
  to inspect or back up by hand; nothing here needs joins or queries beyond
  "list by project".
- **Restart proof is trivial.** A new process re-reads the files; there is no
  cache to warm and no daemon state. (Verified by test: store re-opened from
  the same root returns the same projects, chats and messages.)
- **Honest limit.** This is not a multi-process store: the engine is one
  process serving one page, and the process lock covers that. A second
  process writing the same state dir concurrently is already unsupported for
  `settings.json` in the same way.

If chat volume ever outgrows this (thousands of long chats), SQLite behind the
same `StudioStore` interface is the follow-up; callers do not change.

## API

All under `/api/v1/studio`, behind the existing gates: `EngineApp` token /
session checks and `CadApp`'s Host check and `x-cad-viewer` guard on
mutations. No new auth.

| Route | Purpose |
|---|---|
| `GET/POST /studio/projects` | List / create (`{name, files?}`) |
| `GET/PATCH/DELETE /studio/projects/<id>` | Read / rename or replace files / delete (cascades to chats) |
| `GET/POST /studio/projects/<id>/chats` | List project chats / create (`{title?}`) |
| `GET/PATCH/DELETE /studio/chats/<id>` | Read (with messages) / rename / delete |
| `POST /studio/chats/<id>/messages` | Append a user message (`{content}`), no LLM call |
| `GET/PUT /studio/llm` | Read config (+ `hasApiKey`) / validate and store config; `apiKey`, when given, is encrypted and persisted; when omitted, the stored key is preserved |
| `GET /studio/root` | The studio browse root as `{root}` (absolute, existing): `CAD_STUDIO_ROOT` when set, else the engine's `start` (the working folder at launch) |
| `GET /studio/browse?path=<rel>` | List the directory at `root/<rel>` (`rel` defaults to `""`, the root): `{root, path, parent, entries}` with entries `{name, path, kind, isCad}`, directories first, hidden entries skipped, capped at 200. Paths escaping the root after resolution (including through symlinks) are 400; a missing directory is 404 |
| `POST /studio/chats/<id>/run` | Append `{content}` as a user message, run the agent loop, answer with the chat (messages including tool calls/results) |
| `POST /studio/chats/<id>/run/stream` | Same as `run`, but SSE (`text/event-stream`), one event per step — see Streaming below |

Unknown fields, wrong types and out-of-range values are 400 `ValueError`
answers through the existing `_dispatch` funnel, matching other routes.
Unknown ids are 404 `ApiError`.

### LLM config validation (no live calls)

`PUT /studio/llm` validates only: `baseURL` is an absolute `http`/`https` URL
with a host and no embedded credentials; `model` is a non-empty string;
`temperature` (if present) is a number in `[0, 2]`; `maxTokens` (if present)
is an integer in `[1, 128000]`; `apiKey` (if present) is a non-empty string.
No request is made to the endpoint. Validation lives in
`studio.validate_llm_config` and is unit-tested directly.

## Tool set

Narrow, typed, project-scoped. Each tool's handler receives the chat's
project and refuses anything outside it. Read tools use `CadApp`; write
tools use the project's own script directory and the `cad` subprocess /
`ExportJobs`, never the CAD kernel in the server process.

- `list_project_files` — `{}` → the project's files, each with its document
  id/kind when the engine knows it (`CadApp.documents`).
- `open_document` — `{file}` (a path or id in the project) → the document
  envelope (`CadApp.envelope` / `POST /api/v1/documents` semantics). The
  browser navigates to the returned id.
- `get_document` — `{id}` (a document id in the project) → the envelope:
  name, kind, state, exports, source presence. No contents are fetched.
- `create_model_file` — `{name, code}` → writes a build123d model script
  into `<state>/studio/projects/<project_id>/scripts/`. `name` must be a
  plain `.py` basename (no directories, `..`, or other suffixes); code is
  capped at 200,000 characters. Returns the absolute path.
- `run_model` — `{file}` (a script name or absolute path inside the
  project's script directory) → runs `cad run <script>` as a subprocess
  (the same entry the cad skill uses; the engine daemon builds in worker
  processes), parses the printed `id:` / `view:` lines, registers the
  script path and document id in the project, and returns id + view URL
  (the view URL is stripped from the stored tool result — see Streaming).
  A non-zero exit or missing id is returned as a tool error with the
  build output, so the model can fix and retry; the loop never crashes.
- `export_document` — `{id, format}` → starts an export through the
  in-process `CadApp.exports` (`ExportJobs.create`, with the document's
  envelope revision and the session epoch) for a format the envelope
  lists, and returns the job id/state. The download itself stays the
  browser's, via `/api/v1/exports/<job>/file`.

Deliberately absent: parameter setting, editing files outside the
project's script directory, and any write to a file not created by
`create_model_file` or listed in the project.

## Agent loop

`AgentLoop.run` sends the chat history (system prompt + stored messages) with
the tool definitions, then loops at most `maxSteps` (8) times: the system prompt carries a canonical build123d script template (import, `@model` returning a Shape, `bd.Pos` placement, subtraction for holes) so generated scripts follow the verified pattern.

1. POST `{baseURL}/chat/completions` (OpenAI protocol, `tools` + `tool_choice: "auto"`).
2. If the assistant reply has `tool_calls`, execute each against the
   registry (unknown tool / bad arguments → a `tool` message saying so, not a
   crash), append assistant + `tool` messages, and continue.
3. Otherwise append the final assistant message and stop.

LLM failures (network, non-2xx, malformed JSON) abort the run with an error
the API answers as 502 and persist nothing beyond the user message already
appended. The loop never retries on its own and never invents a reply. A
401/403 from the provider answers as a friendly "the API key was rejected or
is missing; set it in Settings -> Studio" (never the upstream body), and a
missing base URL/model answers 409 "LLM not configured" rather than a stack
trace. A missing API key alone is not an error: local endpoints may need
none, and only a provider 401/403 is reported as a key problem.

## Streaming

`POST /studio/chats/<id>/run/stream` is the primary run path; `run` remains
as the non-streaming fallback. Both drive the same `AgentLoop` — implemented
once as a generator (`AgentLoop.stream`), which `run` drains to completion.
The LLM client stays non-streaming: streaming is per-step, not per-token.

Preflight refusals (unknown chat, unconfigured LLM, corrupt key) answer as
JSON errors before any event, exactly like `run`. Once headers are sent,
the route emits:

- `accepted` — `{"chatId"}` immediately after the user message is stored.
- `assistant` — `{"id", "content"}` after each model reply with non-empty
  content (the stored message).
- `tool_call` — `{"id", "name"}` when a tool starts (name only).
- `tool_result` — `{"id", "name", "result"}` after the tool finishes, with
  internal URLs stripped (below).
- `error` — `{"message"}` on failure, then `done` — `{"chat"}` with the
  final chat, which reconciles the client's incremental state.

Tool results are stripped server-side before they are stored or sent:
`view` and `token` keys are removed recursively (the `run_model` `view`
URL carries a token; the client navigates via `id` instead). The client
also strips them defensively when expanding a tool row.

The floating chat window renders optimistically: on send it appends a pending user
bubble ("Sending…"), a "Working…" row while streaming, and a spinner in
the send button; `accepted` normalises the bubble, `assistant` /
`tool_result` append incrementally, `error` marks the bubble failed and
restores the draft, and `done` reconciles with the final chat. If the
stream request itself fails before any event, the chat window falls back to
`runChat`. Tool rows are collapsed by default, showing only the tool name
and status (running spinner / check / error); expanding shows the full
result JSON, pretty-printed and scrollable.

## Composer draft preservation

`StudioChatWindow.send()` never clears the draft before the send succeeds: the
draft is cleared only after `runChat` resolves, and on failure the draft is
kept, the error is shown, and focus returns to the composer. Before sending,
the chat window preflights the LLM config (via `StudioSource.llm.load()`): with
no base URL or no model it shows the same friendly "LLM is not configured"
error naming Settings -> Studio and does not send. There is no project-files
UI: the backend `files` field stays, and nothing in the UI reads or writes it.

## Security

- **Gates.** Every route inherits the Host check, token/session auth and the
  `x-cad-viewer` cross-site POST guard. No CORS headers are added.
- **API key (encryption at rest).** Accepted on `PUT /studio/llm` and
  encrypted with Fernet (`cryptography`, a required dependency) under a
  master key generated once with `secrets.token_bytes`, stored owner-only
  (0600) at `<state>/studio/secrets.key` (created atomically). `llm.json`
  holds only the `apiKeyCiphertext`; no file under the studio root contains
  the plaintext. A fresh process decrypts the stored key on first use, so
  restarts keep it. `PUT` without `apiKey` preserves the stored ciphertext;
  `GET` returns `hasApiKey` only. A missing/corrupt master key or
  undecryptable ciphertext answers 409 naming the problem (delete
  `secrets.key` and re-enter the key) — never a crash loop. The key is
  never logged. The master key protects against casual file inspection,
  not against a local user who can read `secrets.key` itself.
- **SSRF.** The LLM base URL is user-supplied by the same local user who
  already controls the engine; validation rejects credential-bearing URLs and
  non-http(s) schemes. The engine does not proxy arbitrary URLs — only the
  configured chat-completions endpoint, server-side.
- **Project scope for writes.** `create_model_file` accepts only a plain
  `.py` basename and writes only under the chat's own
  `<state>/studio/projects/<project_id>/scripts/`; `run_model` resolves
  only paths inside that directory (resolved, so `..` and symlinks cannot
  escape) and registers only the script path and the built document id in
  the project; `export_document` only exports documents already in the
  project. The model can only name what the person put in the project, or
  what it created inside it.
- **Builds as subprocesses.** `run_model` shells out to the device's `cad`
  entry (`cad run <script>`) exactly as the cad skill does; the engine
  daemon builds in worker processes, so the server process never imports
  the CAD kernel. The subprocess gets only the script path as an argument
  (no shell), is time-boxed, and its failure is a tool result.

## Viewer UI

`apps/web/src/studio/` holds only `studioClient.js` — the fetch client over
`/api/v1/studio`, sending the guard header on mutations. The UI lives in
`@cad/ui` (`src/studio/`), mounted by `App.tsx` through `CadViewer` /
`FileViewer` as a `StudioSource` wrapping that client:

- Projects live on the home, below Recent: `ProjectsSection.jsx` lists
  project cards (name, chat count, last updated) with a New affordance and
  a name + Create project form. Clicking a card enters project mode.
- Project mode is `?project=<id>` in the URL (read on load and on
  `popstate`, pushed on enter/exit, preserved when a document is shown).
  The navbar shows the project name, the viewport reuses the normal
  renderer pipeline for the loaded document (an empty 3D stage — a grid
  background filling the viewport — when none is loaded), and a
  `tool_result` with an `id` loads that document in place. On entering a
  project the most recent model auto-loads in the viewport.
- Models built/opened in the project are listed in a left models panel
  docked beside the viewport (216px, the viewer's panel width, with a
  panel-edge collapse toggle, `aria-expanded`; open by default when the
  project has models, closed when empty), derived from `tool_result`
  `id`s in the `listChats` payload directly — which already includes
  full messages — deduped, most-recent first. `getChat` is used only
  for the active chat, so a failed `getChat` never loses a model.
- In project mode, Quick Edit is hidden in the renderer (Studio chat is the
  chat surface), the navbar has no history buttons and no renderer file panel
  (the Studio Models panel is the only left panel).
- `StudioChatWindow.jsx` is a borderless, floating bottom-centred chat
  window over the viewport with two screens inside it: home (previous
  chats, most-recently-used first by last message `created`, with a
  prompt box that creates a new chat and sends the message in it) and
  chat (thread fading toward the top via a mask gradient, composer, and
  a back button to home — no chat selector, no New chat button in chat
  view). Selected elements show as reference chips in the project prompt
  (like Quick Edit) and are sent as `Selected: <label>` lines; the back
  button sits in the prompt row, not in a header. The chat log fades fully out (`opacity-0`,
  `pointer-events-none`) when neither hovered nor focused, leaving only
  the prompt box; hover or focus fades it back in. It has no left
  sidebar, project-files list, Add-by-path input or directory browser.
- The thread and home list scroll to the bottom whenever a message arrives or
  a chat opens; the composer sends on Enter (Shift+Enter for a newline) and
  auto-grows to eight rows.
- A chat whose title is still the default "New chat" is auto-named from its
  first user message (first 48 characters, with "…" if truncated), once.

- LLM config lives in the existing Settings dialog as a Studio section
  (`settingsSections.js`, gated on the `studio` menu capability), opened
  from the navbar cog. Its text/password rows save on blur or Enter through
  `PUT /studio/llm`; the key field is password-type, never prefilled, and
  is only sent when the person types a new one — a blank key preserves the
  stored key. Locale copy is in the shared UI package's locale files.

## Tests

- `tests/python/packages/cad_server/viewer/test_studio.py` — store
  round-trip through a fresh store instance on the same root (restart proof),
  project/chat/message CRUD and cascade delete, LLM config validation
  (valid, bad URL, bad ranges, unknown fields), key encryption at rest
  (fresh vault decrypts, `PUT` without key preserves, no plaintext under
  the studio root, corrupt/missing master key is a clear error), write
  tools (traversal rejection, `run_model` id/view parsing and project-file
  registration against a fake runner, failure as a tool result,
  `export_document` via a stub `ExportJobs`), and a full mock-LLM loop
  that creates and runs a model.
- `tests/python/packages/cad_server/viewer/test_studio_api.py` — HTTP CRUD
  through `create_cad_app` + `handler.serve` (Host/guard gates included:
  mutation without `x-cad-viewer` is 403), `PUT` without `apiKey`
  preserving the stored key, and the agent loop against a
  mock OpenAI server (stdlib `http.server` in the test process) that first
  answers a `tool_calls` reply and then a final reply; asserts the tool ran
  project-scoped, messages persisted, and no live endpoint was contacted.
- `apps/web/src/studio/studioClient.test.mjs` — client request shapes and
  guard header, node:test.

## Follow-ups (not in this PR)

- Cancellation of an in-flight run.
- `run_model` returns the build output only on failure; surfacing build
  warnings on success is a refinement, not a correctness gap.
