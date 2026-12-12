"""The view registry: polled delivery, liveness and focus."""

from __future__ import annotations

import unittest

from cad._mcp import views
from cad._mcp.views import ViewRegistry


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class ViewRegistryTest(unittest.TestCase):
    def test_a_poll_hands_over_what_waits_at_once_and_never_holds_the_call(self) -> None:
        clock = _Clock()
        registry = ViewRegistry(clock=clock)
        registry.register("v1", surface="tab", thread_id="t", model=None)
        self.assertEqual(registry.poll("v1"), [])
        self.assertEqual(registry.post(["v1"], {"type": "show", "model": "/a.step"}), 1)
        self.assertEqual([(event["type"], event["model"]) for event in registry.poll("v1")], [("show", "/a.step")])
        self.assertEqual(registry.poll("v1"), [])
        # A view gone while its sync was in flight (it closed) has nothing waiting, and takes nothing more.
        registry.post(["v1"], {"type": "show", "model": "/b.step"})
        clock.now += views.LIVE_SECONDS + 1
        self.assertEqual(registry.live(), [])
        self.assertEqual(registry.poll("v1"), [])
        self.assertEqual(registry.post(["v1"], {"type": "show", "model": "/c.step"}), 0)

    def test_live_views_are_most_recently_focused_first_and_stale_ones_expire(self) -> None:
        clock = _Clock()
        registry = ViewRegistry(clock=clock)
        registry.register("old", surface="tab", thread_id="t", model=None)
        clock.now += 1
        registry.register("new", surface="agent", thread_id="t", model="/b.step")
        self.assertEqual([view.id for view in registry.live("t")], ["new", "old"])
        # Polling is not focus: every view polls each second. A view says when it has focus.
        clock.now += 1
        registry.register("old", surface="tab", thread_id="t", model=None)
        self.assertEqual([view.id for view in registry.live("t")], ["new", "old"])
        registry.report("old", model=None)
        self.assertEqual([view.id for view in registry.live("t")], ["old", "new"])
        # A tab in the background, whose page the browser wakes about once a minute, stays live.
        clock.now += 61
        registry.register("new", surface="agent", thread_id="t", model="/b.step")
        registry.register("old", surface="tab", thread_id="t", model=None)
        clock.now += views.LIVE_SECONDS - 1
        registry.register("new", surface="agent", thread_id="t", model="/b.step")
        self.assertEqual([view.id for view in registry.live("t")], ["old", "new"])
        clock.now += 2
        self.assertEqual([view.id for view in registry.live("t")], ["new"])


    def test_a_view_that_said_no_one_sees_it_stays_live_until_it_is_seen_again_for_so_long(self) -> None:
        clock = _Clock()
        registry = ViewRegistry(clock=clock)
        registry.register("v1", surface="tab", thread_id="t", model=None, hidden=True)
        clock.now += views.HIDDEN_SECONDS - 1
        self.assertEqual(registry.post(["v1"], {"type": "show", "model": "/a.step"}), 1)
        registry.register("v1", surface="tab", thread_id="t", model=None)
        self.assertEqual([request["model"] for request in registry.poll("v1")], ["/a.step"])
        registry.register("v1", surface="tab", thread_id="t", model=None, hidden=True)
        clock.now += views.HIDDEN_SECONDS + 1
        self.assertEqual(registry.live(), [])

if __name__ == "__main__":
    unittest.main()
