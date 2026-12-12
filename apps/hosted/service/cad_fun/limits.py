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
* the authorization server's routes no credential comes with, by address: ``/oauth/authorize``,
  ``AUTHORIZATIONS_A_MINUTE`` a minute; ``/oauth/token`` and ``/oauth/revoke``, ``TOKENS_A_MINUTE``; and an app's
  client metadata document read for a caller (only where it is read, not where it is held already),
  ``FETCHES_A_MINUTE``, counted before it is asked for;
* a report (``/report``), ``REPORTS_AN_HOUR`` an hour from an address, and never a count of everyone's (a report is
  one small item, and a day's total would let whoever is reported silence the form); the operator is told of a
  document once a day (``noticed``), and of ``NOTICES_A_DAY`` reports a day at most, the mailbox's guard
  (``reports.py``);
* a wait for a task's end (``?wait=``, ``cad_wait``: ``tasks.Tasks.wait``), which holds one of the API function's
  instances for as long as it waits: ``WAITS_HELD`` begun in ``WAIT_WINDOW`` seconds an account, and
  ``waits_held_by_all`` from everyone. A wait past either is not refused: it is answered at once, as ``wait=0`` is.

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

__all__ = ["ACCOUNT_A_MINUTE", "API_CONCURRENCY", "AUTHORIZATIONS_A_MINUTE", "FETCHES_A_MINUTE", "Limits",
           "NOTICES_A_DAY", "REGISTRATIONS_AN_HOUR", "REPORTS_AN_HOUR", "TOKENS_A_MINUTE", "VISITOR_A_MINUTE",
           "WAITS_HELD", "WAITS_HELD_BY_ALL", "WAIT_WINDOW", "waits_held_by_all"]

ACCOUNT_A_MINUTE = 600
VISITOR_A_MINUTE = 120
REGISTRATIONS_AN_HOUR = 10
AUTHORIZATIONS_A_MINUTE = 30
TOKENS_A_MINUTE = 60
FETCHES_A_MINUTE = 10
REPORTS_AN_HOUR = 5
NOTICES_A_DAY = 50
MINUTE, HOUR, DAY = 60, 3600, 86400

# The waits. A wait holds an instance of the API function for ``tasks.MAX_WAIT`` (20 seconds) at most, no longer than
# a window, so the waits held at any moment were begun in two windows at most. The API function's instances are its
# reserved concurrency (the stack's ``ApiConcurrency``, 50 by default, given the function as ``API_CONCURRENCY``):
# everyone's waits begun in a window are 30% of it (``waits_held_by_all``: 15 of the 50), so waits hold at most twice
# that, 30 instances, 60% of the 50, and the other 40% answer every other request however many wait. An account's
# own, ``WAITS_HELD``, keeps one account from taking all of everyone's.
WAIT_WINDOW = 20
WAITS_HELD = 6
API_CONCURRENCY = 50  # the stack's ApiConcurrency by default, and what a stage that reserves none is counted as


def waits_held_by_all(concurrency: int = API_CONCURRENCY) -> int:
    """Everyone's waits begun in a window, for an API function of ``concurrency`` instances (0, none reserved: counted
    as ``API_CONCURRENCY``): 30% of them, so the two windows a moment's waits were begun in hold 60% at most."""
    return max(1, (concurrency or API_CONCURRENCY) * 3 // 10)


WAITS_HELD_BY_ALL = waits_held_by_all()  # 15


class Limits:
    """The counts (the module), in the codes table given."""

    def __init__(self, codes: Table, clock: Callable[[], float] = time.time, *,
                 concurrency: int = API_CONCURRENCY) -> None:
        self.codes, self.clock = codes, clock
        self.waits_by_all = waits_held_by_all(concurrency)

    def _over(self, key: str, most: int, seconds: int) -> int | None:
        """``key`` counted once more: None while it is within ``most`` in its window, else the seconds to wait."""
        return seconds if count(self.codes, key, seconds, self.clock()) > most else None

    def account(self, account: str) -> int | None:
        return self._over(f"count:account:{sha256(account)}", ACCOUNT_A_MINUTE, MINUTE)

    def visitor(self, request: Any) -> int | None:
        return self._over(f"count:visitor:{sha256(client_address(request))}", VISITOR_A_MINUTE, MINUTE)

    def registration(self, request: Any) -> int | None:
        return self._over(f"count:register:{sha256(client_address(request))}", REGISTRATIONS_AN_HOUR, HOUR)

    def authorization(self, request: Any) -> int | None:
        return self._over(f"count:authorize:{sha256(client_address(request))}", AUTHORIZATIONS_A_MINUTE, MINUTE)

    def token(self, request: Any) -> int | None:
        return self._over(f"count:token:{sha256(client_address(request))}", TOKENS_A_MINUTE, MINUTE)

    def fetch(self, request: Any) -> int | None:
        return self._over(f"count:fetch:{sha256(client_address(request))}", FETCHES_A_MINUTE, MINUTE)

    def report(self, request: Any) -> int | None:
        """A report from ``request``'s address: the seconds to wait where its address is past its reports an hour."""
        return self._over(f"count:report:{sha256(client_address(request))}", REPORTS_AN_HOUR, HOUR)

    def noticed(self, document: str) -> bool:
        """Whether the operator may be told of a report of ``document`` now: its first today."""
        return count(self.codes, f"count:noticed:{sha256(document)}", DAY, self.clock()) == 1

    def wait(self, account: str) -> bool:
        """One more wait of ``account``'s begun: whether it may hold its instance (within the account's waits and
        everyone's), else it is answered at once."""
        return (self._over(f"count:wait:{sha256(account)}", WAITS_HELD, WAIT_WINDOW) is None
                and self._over("count:waits", self.waits_by_all, WAIT_WINDOW) is None)

    def notice(self) -> int:
        """One more notice told to the operator today: today's count."""
        return count(self.codes, "count:notices", DAY, self.clock())
