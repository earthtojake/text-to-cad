-- The hosted service's tables (docs/design/hosted.md). Times are ISO 8601 UTC text; ids are 22 base64url
-- characters; a hash is the lowercase hex SHA-256 of a secret, which is never kept itself. Deleting an account
-- deletes every row of it, by the foreign keys (D1 enforces them).

-- An account: one person, however many ways they sign in.
CREATE TABLE accounts (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,            -- lowercased; an identity whose verified email is this joins the account
  name TEXT NOT NULL DEFAULT '',
  plan TEXT NOT NULL DEFAULT 'free',
  created TEXT NOT NULL
);

-- A way to sign in: `github:<numeric id>`, `google:<sub>`, `email:<lowercased address>`.
CREATE TABLE identities (
  identity TEXT PRIMARY KEY,
  provider TEXT NOT NULL CHECK (provider IN ('github', 'google', 'email')),
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  email TEXT NOT NULL,
  created TEXT NOT NULL,
  used TEXT
);
CREATE INDEX identities_account ON identities (account);

-- Who may make an account while SIGNUP is `allowlist`.
CREATE TABLE allowlist (
  email TEXT PRIMARY KEY,                -- lowercased
  added TEXT NOT NULL
);

-- A browser's session cookie, `cad_session`: 30 days, renewed on use.
CREATE TABLE sessions (
  hash TEXT PRIMARY KEY,
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  created TEXT NOT NULL,
  expires TEXT NOT NULL,
  used TEXT NOT NULL
);
CREATE INDEX sessions_account ON sessions (account);

-- A personal token (`cad_pat_...`), for CI through CAD_TOKEN.
CREATE TABLE tokens (
  id TEXT PRIMARY KEY,
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  hash TEXT NOT NULL UNIQUE,
  scopes TEXT NOT NULL DEFAULT 'cad:read cad:build',
  created TEXT NOT NULL,
  expires TEXT,                          -- null: none
  used TEXT
);
CREATE INDEX tokens_account ON tokens (account);

-- A file of an account, by its name; `name_key` is its collision key, so two names of one key are one file.
CREATE TABLE files (
  id TEXT PRIMARY KEY,
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  name_key TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('xbf', 'step', 'stl', '3mf', 'glb', 'dxf', 'py')),
  revision INTEGER NOT NULL,             -- the current one; a commit compares and sets it
  bytes INTEGER NOT NULL,
  created TEXT NOT NULL,
  updated TEXT NOT NULL,
  made_by_build TEXT,
  made_by_module TEXT,
  UNIQUE (account, name_key)
);

-- One committed state of a file: its manifest is a/<account>/m/<file>/<revision> in R2.
CREATE TABLE revisions (
  file TEXT NOT NULL REFERENCES files (id) ON DELETE CASCADE,
  revision INTEGER NOT NULL,
  bytes INTEGER NOT NULL,
  created TEXT NOT NULL,
  build TEXT,
  PRIMARY KEY (file, revision)
);

-- A pack an account holds: a/<account>/p/<pack> in R2, named by its SHA-256.
CREATE TABLE packs (
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  id TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  created TEXT NOT NULL,
  PRIMARY KEY (account, id)
);

-- The packs a revision names: what the daily sweep keeps.
CREATE TABLE revision_packs (
  file TEXT NOT NULL,
  revision INTEGER NOT NULL,
  account TEXT NOT NULL,
  pack TEXT NOT NULL,
  PRIMARY KEY (file, revision, pack),
  FOREIGN KEY (file, revision) REFERENCES revisions (file, revision) ON DELETE CASCADE
);
CREATE INDEX revision_packs_pack ON revision_packs (account, pack);

-- A document's one public link, pinned to a revision.
CREATE TABLE shares (
  id TEXT PRIMARY KEY,
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  file TEXT NOT NULL UNIQUE REFERENCES files (id) ON DELETE CASCADE,
  revision INTEGER NOT NULL,
  with_source INTEGER NOT NULL DEFAULT 1,
  created TEXT NOT NULL,
  updated TEXT NOT NULL
);
CREATE INDEX shares_account ON shares (account);

-- A run of one module on the account's machine; its row is the state an MCP task reads.
CREATE TABLE builds (
  id TEXT PRIMARY KEY,
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  name TEXT NOT NULL,                    -- the module's
  revision INTEGER,                      -- the module's revision it ran
  state TEXT NOT NULL CHECK (state IN ('queued', 'running', 'done', 'failed', 'cancelled')),
  created TEXT NOT NULL,
  started TEXT,
  ended TEXT,
  seconds REAL,
  result TEXT                            -- the build's result, JSON, once it ends
);
CREATE INDEX builds_account ON builds (account, created);

-- The machine's awake time an account used, a calendar month (UTC) a row.
CREATE TABLE usage (
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  month TEXT NOT NULL,                   -- `2026-12`
  builder_seconds REAL NOT NULL DEFAULT 0,
  PRIMARY KEY (account, month)
);

-- An exported file, x/<id>/<name> in R2 for a day.
CREATE TABLE exports (
  id TEXT PRIMARY KEY,
  account TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  format TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  created TEXT NOT NULL
);
CREATE INDEX exports_created ON exports (created);
