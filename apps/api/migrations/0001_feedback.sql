-- The feedback people send (src/feedback.mjs, POST /v1/feedback): one row a report, as the person sent it and
-- checked field by field. Never an IP address or a user agent. `country` is where Cloudflare placed the request.
-- `status` is ours, for triage: `new` until someone has read it.
CREATE TABLE feedback (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  kind TEXT NOT NULL,
  message TEXT NOT NULL,
  email TEXT,
  source TEXT NOT NULL,
  version TEXT,
  platform TEXT,
  app TEXT,
  language TEXT,
  page TEXT,
  alert TEXT,
  country TEXT,
  status TEXT NOT NULL DEFAULT 'new'
);

CREATE INDEX feedback_created_at ON feedback (created_at);
