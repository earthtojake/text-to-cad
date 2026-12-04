"""cad's environment variables by their earlier spellings (``cad._compat.env``): each is still read, by every place
that reads its current name, where the current name is not set; the current name wins where both are.

People's shells and CI set the earlier spellings, and the scripts that run an earlier release beside this one set
them for both: a spelling that stopped being read would move the viewer's folder or port, or lift a cap, silently.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

from cad._compat import env  # noqa: E402

EARLIER = {
    "CAD_RUNTIME_DIR": "CAD_ENGINE_DIR",
    "CAD_VIEWER_PORT": "CAD_ENGINE_PORT",
    "CAD_VIEWER_DEFAULT_PORT": "CAD_ENGINE_DEFAULT_PORT",
    "CAD_WORKERS": "CAD_ENGINE_WORKERS",
    "CAD_WORKER_RSS_MB": "CAD_ENGINE_WORKER_RSS_MB",
    "CAD_WORKER_CEILING_MB": "CAD_ENGINE_WORKER_CEILING_MB",
    "CAD_IN_WORKER": "CAD_ENGINE_WORKER",
    "CAD_CHECK_SECONDS": "CAD_ENGINE_CHECK_SECONDS",
    "CAD_CHECK_RSS_MB": "CAD_ENGINE_CHECK_RSS_MB",
    "CAD_REMOTE_URL": "CAD_SHARE_URL",
}


def only(**variables: str):
    """The process's environment with none of the table's names but ``variables``."""
    kept = {key: value for key, value in os.environ.items() if key not in EARLIER and key not in EARLIER.values()}
    return mock.patch.dict(os.environ, {**kept, **variables}, clear=True)


class TheTable(unittest.TestCase):
    def test_it_is_pinned_whole(self) -> None:
        # A spelling added or dropped is a change to what people's shells set, made on purpose.
        self.assertEqual(env.EARLIER, EARLIER)

    def test_each_earlier_spelling_is_read_where_the_current_is_not_set(self) -> None:
        for current, earlier in EARLIER.items():
            with self.subTest(earlier=earlier):
                self.assertEqual(env.get(current, environ={earlier: "7"}), "7")
                self.assertEqual(env.named(current, environ={earlier: "7"}), earlier)
                self.assertEqual(env.get(current, "none", environ={}), "none")
                self.assertEqual(env.named(current, environ={}), current)

    def test_the_current_name_wins(self) -> None:
        for current, earlier in EARLIER.items():
            with self.subTest(current=current):
                self.assertEqual(env.get(current, environ={earlier: "7", current: "8"}), "8")
                self.assertEqual(env.named(current, environ={earlier: "7", current: "8"}), current)

    def test_a_name_of_no_earlier_spelling_is_os_environ_get(self) -> None:
        self.assertEqual(env.get("CAD_STATE_DIR", environ={"CAD_STATE_DIR": "x"}), "x")
        self.assertIsNone(env.get("CAD_STATE_DIR", environ={"CAD_ENGINE_DIR": "x"}))


class EachReaderReadsTheEarlierSpelling(unittest.TestCase):
    def test_the_runtime_folder(self) -> None:
        from cad._state import places

        with tempfile.TemporaryDirectory() as folder:
            kept = {"CAD_STATE_DIR": os.path.join(folder, "state"), "CAD_CACHE_DIR": os.path.join(folder, "cache")}
            with only(CAD_ENGINE_DIR=folder, **kept):
                self.assertEqual(places.engine_dir(), Path(os.path.realpath(folder)))
                self.assertIsNone(places.appdata_engine_dir())
            with only(CAD_ENGINE_DIR=os.path.join(folder, "earlier"), CAD_RUNTIME_DIR=folder, **kept):
                self.assertEqual(places.engine_dir(), Path(os.path.realpath(folder)))

    def test_the_viewer_s_port_and_default_port(self) -> None:
        from cad._viewer import service

        with only(CAD_ENGINE_PORT="4321", CAD_ENGINE_DEFAULT_PORT="4322"):
            self.assertEqual(service.environment_port(), 4321)
            self.assertEqual(service.default_port(), 4322)
        with only(CAD_ENGINE_PORT="no"), self.assertRaisesRegex(ValueError, r"^CAD_ENGINE_PORT='no' is not a port$"):
            service.environment_port()
        with only(CAD_VIEWER_PORT="no", CAD_ENGINE_PORT="1"), \
                self.assertRaisesRegex(ValueError, r"^CAD_VIEWER_PORT='no' is not a port$"):
            service.environment_port()

    def test_the_workers_cap_memory_and_ceiling(self) -> None:
        from cad._engine import record, worker

        with only(CAD_ENGINE_WORKERS="3", CAD_ENGINE_WORKER_RSS_MB="5000", CAD_ENGINE_WORKER_CEILING_MB="6000"):
            self.assertEqual(record.worker_cap(), 3)
            self.assertEqual(worker.rss_cap_mb(), 5000.0)
            self.assertEqual(worker.memory_ceiling_mb(), 6000.0)
        with only(CAD_ENGINE_WORKER_RSS_MB="0", CAD_ENGINE_WORKER_CEILING_MB="0"):
            self.assertIsNone(worker.rss_cap_mb())
            self.assertIsNone(worker.memory_ceiling_mb())

    def test_a_manufacturing_check_s_limits(self) -> None:
        from cad._engine import worker

        with only(CAD_ENGINE_CHECK_SECONDS="12", CAD_ENGINE_CHECK_RSS_MB="34"):
            seconds, memory, notes = worker.check_limits(cap=lambda: None)
        self.assertEqual((seconds, memory(), notes), (12.0, 34.0, ()))
        with only(CAD_ENGINE_CHECK_SECONDS="-1"):
            seconds, _memory, notes = worker.check_limits(cap=lambda: None)
        self.assertEqual(seconds, worker.CHECK_SECONDS)
        self.assertEqual(notes, ("CAD_ENGINE_CHECK_SECONDS='-1' is no number of zero or more: the default holds",))

    def test_the_mark_of_a_worker_s_process(self) -> None:
        from cad._engine import readers

        with only(CAD_ENGINE_WORKER="1"):
            self.assertIsNone(readers.reach(__file__, start=False))
            self.assertEqual(readers.last_reason, "a reader or a worker reads in its own process")

    def test_the_remote_s_origin_said_once(self) -> None:
        import contextlib
        import io

        from cad._state import services

        told = io.StringIO()
        with only(CAD_SHARE_URL="http://127.0.0.1:9/"), mock.patch.object(services, "_TOLD", set()), \
                contextlib.redirect_stderr(told):
            self.assertEqual(services.remote_url(), "http://127.0.0.1:9")
            self.assertEqual(services.remote_url(), "http://127.0.0.1:9")
        self.assertEqual(told.getvalue(), "cad: CAD_SHARE_URL is CAD_REMOTE_URL now; it is read for one more minor "
                                          "release\n")
        told = io.StringIO()
        with only(CAD_SHARE_URL="http://127.0.0.1:9", CAD_REMOTE_URL="http://127.0.0.1:8"), \
                mock.patch.object(services, "_TOLD", set()), contextlib.redirect_stderr(told):
            self.assertEqual(services.remote_url(), "http://127.0.0.1:8")
        self.assertEqual(told.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
