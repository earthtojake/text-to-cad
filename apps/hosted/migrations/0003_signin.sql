-- Signing in by an email code (docs/design/hosted.md, "Signing in, sessions and tokens"): the code an address was
-- mailed, and the hourly counters that cap the mail and the tries. Each is changed by one statement, so requests at
-- once cannot each see the same count.

-- The code mailed to an address, until it is used, it has been tried 5 times or it expires; a new code for the address
-- replaces it. `key` is the address's SHA-256, `hash` that of `<address>:<code>`, `browser` that of the secret in the
-- cookie of the browser that asked for it (`cad_email`).
CREATE TABLE email_codes (
  key TEXT PRIMARY KEY,
  hash TEXT NOT NULL,
  browser TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0,
  expires TEXT NOT NULL
);
CREATE INDEX email_codes_expires ON email_codes (expires);

-- A count of an hour: codes mailed to an address (`mail:address:<sha256>`) and from a client (`mail:client:<sha256>`),
-- and codes tried for an address (`try:address:<sha256>`). It starts again at 1 once `until` has passed.
CREATE TABLE counters (
  key TEXT PRIMARY KEY,
  count INTEGER NOT NULL,
  until TEXT NOT NULL
);
CREATE INDEX counters_until ON counters (until);
