import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cad._state.settings import read_section, write_section


class SettingsTest(unittest.TestCase):
    def test_each_feature_writes_only_its_own_section(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = tmp / "state" / "settings.json"
        self.assertEqual(read_section("analytics", path=path), {})  # nothing kept yet
        write_section("analytics", {"choice": "off"}, path=path)
        write_section("viewer", {"layout": "list"}, path=path)  # another app, another setting
        self.assertEqual(read_section("analytics", path=path), {"choice": "off"})
        write_section("viewer", None, path=path)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"analytics": {"choice": "off"}})
        path.write_text("{not json", encoding="utf-8")  # a broken file reads as no settings, and the next write mends it
        self.assertEqual(read_section("analytics", path=path), {})
        write_section("analytics", {"choice": "on"}, path=path)
        self.assertEqual(read_section("analytics", path=path), {"choice": "on"})

    def test_a_read_that_meets_another_process_replacing_the_file_is_made_again(self) -> None:
        # On Windows a read of the file while another process renames over it is refused for that moment
        # (``PermissionError``). The settings are replaced by rename, so a read refused is read again, and the
        # person's answers are never taken for none.
        from unittest import mock

        from cad._internal import atomic_replace

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = tmp / "settings.json"
        write_section("share", {"agreed": "2026-01-01T00:00:00Z", "on": False}, path=path)
        real, reads = Path.read_text, []

        def refused_twice(self_, *args, **kwargs):
            if self_ == path:
                reads.append(self_)
                if len(reads) <= 2:
                    raise PermissionError(13, "file is being used by another process")
            return real(self_, *args, **kwargs)

        with mock.patch.object(Path, "read_text", refused_twice), mock.patch.object(atomic_replace.time, "sleep"):
            self.assertEqual(read_section("share", path=path), {"agreed": "2026-01-01T00:00:00Z", "on": False})
        self.assertEqual(len(reads), 3)


class StateFolderTest(unittest.TestCase):
    """The state folder's small files hold what is read of them, and every change of one holds the
    folder's one lock (``file_lock.state``): no lock file of its own, no stamp file."""

    def test_the_settings_feed_and_spool_share_one_lock_and_keep_what_is_read(self) -> None:
        import os
        import time
        from unittest import mock

        from cad._telemetry import recorder as analytics
        from cad._state import language
        from cad._update import newest as updates
        from cad._telemetry import send as telemetry_send

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        state = tmp / "state"
        state.mkdir()
        (state / updates.FILE).write_text(json.dumps({"checked": 0, "feed": {"latest": "1.0.0"}, "dismissed": "1.0.0"}),
                                          encoding="utf-8")  # a field nothing reads, kept by an earlier write
        (state / "install-receipt.json").write_text("{}", encoding="utf-8")  # an earlier release's, left as it was
        # A release's process (a checkout is a development build unless told the version it runs as).
        with mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(state), "CAD_INSTALLATION_VERSION": "0.11.10",
                                          "CAD_UPDATE_CHECK": "", "CI": "",
                                          "DO_NOT_TRACK": "", "CAD_TELEMETRY": ""}):
            language.change({"locale": "ja"})
            analytics.choose(True, by="cli")
            self.assertEqual(updates.feed(get=lambda url: {"files": [{"filename": "cad-9.9.9.tar.gz"}]} if url.endswith("/cad/")
                                          else {"notices": []}), {"latest": "9.9.9"})
            self.assertTrue(analytics.spool({"builds": [{"kind": "xbf", "via": "script", "outcome": "ok", "seconds": 1.0}]}))
            later = time.time() + analytics.FLUSH_SECONDS + 1
            started: list[Path] = []
            self.assertTrue(telemetry_send.start_if_due(now=later, spawn=started.append))
            self.assertFalse(telemetry_send.start_if_due(now=later + 1, spawn=started.append), "one sender a window")
        self.assertEqual(sorted(path.name for path in state.iterdir()),
                         ["install-receipt.json", "releases.json", "settings.json", "settings.lock",
                          "telemetry-spool.jsonl"])
        self.assertEqual(os.stat(state / "settings.lock").st_mtime, later, "the lock's time is the last sender's start")
        self.assertEqual(set(json.loads((state / updates.FILE).read_text(encoding="utf-8"))), {"checked", "feed"})
        self.assertEqual(json.loads((state / "settings.json").read_text(encoding="utf-8"))["language"], {"locale": "ja"})


if __name__ == "__main__":
    unittest.main()
