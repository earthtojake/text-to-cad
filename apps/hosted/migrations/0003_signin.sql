-- Signing in by an email code (docs/design/hosted.md, "Signing in, sessions and tokens"): the codes mailed, and the
-- counters that cap the mail and the wrong codes. Each is changed by one statement, so requests at once cannot each
-- see the same count.

-- A code mailed, until it is used, it has taken its tries or it expires. It belongs to the browser that asked for it:
-- `browser` is the SHA-256 of the secret in that browser's cookie (`cad_email`, which also names `id`), and only that
-- browser's next code replaces it. `hash` is the HMAC-SHA256 of `<id>:<code>` under a key derived from `EXPORT_KEY`;
-- `most` is the tries it may take (5, or 1 past an address's wrong codes of a day).
CREATE TABLE email_codes (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL,
  hash TEXT NOT NULL,
  browser TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0,
  most INTEGER NOT NULL,
  expires TEXT NOT NULL
);
CREATE INDEX email_codes_expires ON email_codes (expires);

-- A count of a window (an hour or a day): codes mailed (`mail:pair:`, `mail:client:`, `mail:day:`) and wrong codes
-- entered (`wrong:pair:`, `wrong:day:`), each key a SHA-256 of the address, the client or both. It starts again at 1
-- once `until` has passed.
CREATE TABLE counters (
  key TEXT PRIMARY KEY,
  count INTEGER NOT NULL,
  until TEXT NOT NULL
);
CREATE INDEX counters_until ON counters (until);
