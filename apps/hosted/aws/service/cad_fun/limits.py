"""How much one caller may ask of the service: counts in the codes table (``auth.store.count``, each one item a
window, gone when its window is), beside the HTTP API's own throttling of the stage and of its cheapest routes
(``template.yaml``), which bounds what every caller together may cost.

Each limit counts a request against one key within a window, and a request past it is answered 429 with
``Retry-After`` (the window's length: the most a caller waits):

* an account, ``ACCOUNT_A_MINUTE`` requests a minute: its API and its MCP server (a request of the CAD app's page
  through ``cad_http`` is counted once, as the MCP call it rides in);
* a visitor of a shared document (a caller of no account of the document's), ``VISITOR_A_MINUTE`` a minute, by
  their address (``auth.basics.client_address``);
* a client registration (``/oauth/register``), ``REGISTRATIONS_AN_HOUR`` an hour from an address;
* a report (``/report``), ``REPORTS_AN_HOUR`` an hour from an address, and ``REPORTS_A_DAY`` a day from everyone,
  of which the first ``NOTICES_A_DAY`` are told to the operator (``reports.py``).

The first two are the replaced service's (600 a minute an account, 120 a public reader); sign-in's own (10 a minute
from an address, and its codes' limits) are ``auth.signin``'s. A count is a write: an account at its limit costs
600 writes a minute. Every key is a digest (of the address, of the account's id), so no count names whom it counts,
and each is gone a window after it began: an account's deletion leaves none that names it.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from .auth.basics import client_address, sha256
from .auth.store import Table, count

__all__ = ["ACCOUNT_A_MINUTE", "Limits", "NOTICES_A_DAY", "REGISTRATIONS_AN_HOUR", "REPORTS_AN_HOUR", "REPORTS_A_DAY",
           "VISITOR_A_MINUTE"]

ACCOUNT_A_MINUTE = 600
VISITOR_A_MINUTE = 120
REGISTRATIONS_AN_HOUR = 10
REPORTS_AN_HOUR = 5
REPORTS_A_DAY = 200
NOTICES_A_DAY = 50
MINUTE, HOUR, DAY = 60, 3600, 86400


class Limits:
    """The counts (the module), in the codes table given."""

    def __init__(self, codes: Table, clock: Callable[[], float] = time.time) -> None:
        self.codes, self.clock = codes, clock

    def _over(self, key: str, most: int, seconds: int) -> int | None:
        """``key`` counted once more: None while it is within ``most`` in its window, else the seconds to wait."""
        return seconds if count(self.codes, key, seconds, self.clock()) > most else None

    def account(self, account: str) -> int | None:
        return self._over(f"count:account:{sha256(account)}", ACCOUNT_A_MINUTE, MINUTE)

    def visitor(self, request: Any) -> int | None:
        return self._over(f"count:visitor:{sha256(client_address(request))}", VISITOR_A_MINUTE, MINUTE)

    def registration(self, request: Any) -> int | None:
        return self._over(f"count:register:{sha256(client_address(request))}", REGISTRATIONS_AN_HOUR, HOUR)

    def report(self, request: Any) -> int | None:
        """A report from ``request``'s address, and one of the day's: the seconds to wait where either is past."""
        return (self._over(f"count:report:{sha256(client_address(request))}", REPORTS_AN_HOUR, HOUR)
                or self._over("count:reports", REPORTS_A_DAY, DAY))

    def notice(self) -> int:
        """One more notice told to the operator today: today's count."""
        return count(self.codes, "count:notices", DAY, self.clock())
