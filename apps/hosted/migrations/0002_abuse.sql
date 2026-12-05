-- Abuse handling (docs/design/hosted.md, "Reports and takedowns"; apps/hosted/ABUSE.md): reports anyone makes of a
-- share, what an operator did about them, shares taken down and accounts suspended. A takedown and an operator's
-- action name a share or an account by its id and hold no foreign key: they outlive the share, the file and the
-- account they name, so a share taken down stays down, and what was done stays on record, whatever is deleted after.

-- An account suspended: when, and the one line it is told when it signs in. Null: not suspended.
ALTER TABLE accounts ADD COLUMN suspended TEXT;
ALTER TABLE accounts ADD COLUMN suspended_reason TEXT;

-- A report of a share, made at /report by anyone: what it says, and no more (no address it came from).
CREATE TABLE reports (
  id TEXT PRIMARY KEY,                   -- the reference the reporter is shown
  share TEXT NOT NULL,                   -- the share's id: this service's, or the earlier share service's
  reason TEXT NOT NULL CHECK (reason IN ('illegal', 'copyright', 'malware', 'harassment', 'other')),
  details TEXT NOT NULL,
  contact TEXT,                          -- an address to answer, where the reporter gave one
  created TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'resolved')),
  resolved TEXT,                         -- when; the daily sweep deletes a report a year after
  resolution TEXT                        -- what was done, in the operator's words
);
CREATE INDEX reports_state ON reports (state, created);
CREATE INDEX reports_share ON reports (share, created);
CREATE INDEX reports_created ON reports (created);

-- A share taken down: its id answers 410 for good, and the document it pinned is shared again by no one, neither its
-- file nor the same bytes (`sha256`, its document's own file's) under another.
CREATE TABLE takedowns (
  share TEXT PRIMARY KEY,
  account TEXT,                          -- its owner then; null for the earlier service's links, which had none
  file TEXT,
  sha256 TEXT,
  created TEXT NOT NULL,
  report TEXT
);
CREATE INDEX takedowns_file ON takedowns (file);
CREATE INDEX takedowns_sha256 ON takedowns (sha256);

-- Every operator action: what, when, on which share or account, for which report. Kept a year.
CREATE TABLE actions (
  id TEXT PRIMARY KEY,
  action TEXT NOT NULL CHECK (action IN ('takedown', 'restore', 'suspend', 'unsuspend', 'resolve')),
  share TEXT,
  account TEXT,
  report TEXT,
  note TEXT NOT NULL DEFAULT '',
  created TEXT NOT NULL
);
CREATE INDEX actions_created ON actions (created);
CREATE INDEX actions_report ON actions (report);
