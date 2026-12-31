-- The feedback people send (src/feedback.mjs, POST /v1/feedback): one row a report, as the person sent it and
-- checked field by field. `message` is NULL on a bug sent from the viewer's error card with no words of its own.
-- Never an IP address or a user agent. `country` is where Cloudflare placed the request.
-- `screenshots` names the objects of the R2 bucket `texttocad-feedback` the report's screenshots are kept as, a JSON
-- list of {key, type, size}. `status` is ours, for triage: `new` until someone has read it.
CREATE TABLE feedback (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  kind TEXT NOT NULL,
  message TEXT,
  email TEXT,
  source TEXT NOT NULL,
  version TEXT,
  platform TEXT,
  app TEXT,
  language TEXT,
  alert TEXT,
  screenshots TEXT,
  country TEXT,
  status TEXT NOT NULL DEFAULT 'new'
);

CREATE INDEX feedback_created_at ON feedback (created_at);
