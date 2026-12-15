"""Which release is newest (`cad/_update/newest.py`): PyPI and the project's notices (`/v1/notices`), read at most once
an hour by a server, in the background, for cad's own update, never the version feed's addresses (`/v1/releases`,
`/v1/versions`, which earlier releases read); and PyPI, asked at once for `cad update`; never said to anyone. No test
reaches the real PyPI or service: each answer is handed in, kept as just read, or a stand-in's on loopback."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import cad
from cad._update import newest as updates
from cad._cli import main as cadgen_main

FEED = {"latest": "0.9.0"}


def pypi_answer(*releases: str, yanked: tuple[str, ...] = ()) -> dict:
    """PyPI's index page for cad (PEP 691) listing ``releases``, each with a wheel and an sdist, yanked (with a
    reason, as PyPI says it) where it is in ``yanked``."""
    return {"meta": {"api-version": "1.4"}, "name": "cad", "versions": list(releases),
            "files": [{"filename": name, "url": f"https://files.pythonhosted.org/{name}", "hashes": {},
                       "yanked": "taken back" if release in yanked else False}
                      for release in releases for name in (f"cad-{release}-py3-none-any.whl", f"cad-{release}.tar.gz")]}


def stand_in(feed: dict | None, notices: list | None = None, asked: list | None = None):
    """A ``get`` for ``updates.feed``: PyPI's JSON naming ``feed``'s ``latest``, the notices' address ``{"notices":
    ...}`` (``feed``'s own by default); None for what is None. ``asked``: each URL."""
    def get(url: str):
        if asked is not None:
            asked.append(url)
        if url.endswith("/cad/"):
            return None if feed is None else pypi_answer(feed["latest"])
        said = (feed or {}).get("notices", []) if notices is None else notices
        return None if said is False else {"notices": said}
    return get


class UpdatesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # A release's process (a checkout is a development build unless told the version it runs as).
        self.environment({"CAD_STATE_DIR": str(self.tmp), "CAD_INSTALLATION_VERSION": "0.8.1", "CI": "",
                          "CAD_UPDATE_CHECK": ""})
        version = mock.patch.object(cad, "__version__", "0.8.1")
        version.start()
        self.addCleanup(version.stop)

    def environment(self, values: dict[str, str]) -> None:
        patched = mock.patch.dict(os.environ, values)
        patched.start()
        self.addCleanup(patched.stop)

    def just_read(self, feed: dict) -> None:
        (self.tmp / updates.FILE).write_text(json.dumps({"checked": time.time(), "feed": feed}), encoding="utf-8")

    def test_every_release_reads_the_feed_but_a_development_build(self) -> None:
        # A development build -- a development version's name, or a source tree not told the version it runs as --
        # reads none. CAD_INSTALL_CHANNEL and CAD_AUTO_UPDATED, which configs of 0.11.11 and earlier set, decide nothing.
        for values, source_tree, expected in (
            ({"CAD_INSTALL_CHANNEL": "claude-directory", "CAD_AUTO_UPDATED": "1"}, False, True),
            ({"CAD_INSTALL_CHANNEL": "dev", "CAD_INSTALLATION_VERSION": ""}, False, True),
            ({"CAD_INSTALLATION_VERSION": ""}, True, False),
            ({"CAD_INSTALLATION_VERSION": "0.8.1"}, True, True),
            ({"CAD_INSTALLATION_VERSION": "0.8.1-dev.20261113120000"}, False, False),
        ):
            with self.subTest(values=values, source_tree=source_tree), mock.patch.dict(os.environ, values), \
                    mock.patch("cad._update.editable._source_tree", return_value=source_tree):
                self.assertEqual(updates.checking(), expected)

    def test_pypi_and_the_notices_are_read_at_most_once_an_hour_and_kept_when_unreachable(self) -> None:
        asked: list[str] = []
        answers = [pypi_answer("0.9.0"), None, pypi_answer("0.9.0", "0.9.1")]
        get = lambda url: asked.append(url) or (answers.pop(0) if url.endswith("/cad/") else {"notices": []})  # noqa: E731
        start = 1_000_000.0
        self.assertEqual(updates.feed(get=get, now=start), {"latest": "0.9.0"})
        # PyPI's own JSON and the notices: neither address of the version feed, which earlier releases read.
        self.assertEqual(asked, ["https://pypi.org/simple/cad/", "https://api.texttocad.dev/v1/notices"])
        updates.feed(get=get, now=start + updates.CHECK_SECONDS - 60)
        self.assertEqual(len(asked), 2)
        # Unreachable an hour later: what was last read stands, and is not asked again that hour.
        self.assertEqual(updates.feed(get=get, now=start + updates.CHECK_SECONDS)["latest"], "0.9.0")
        self.assertEqual(updates.feed(get=get, now=start + updates.CHECK_SECONDS + 60)["latest"], "0.9.0")
        self.assertEqual(len(asked), 4)
        self.assertEqual(updates.feed(get=get, now=start + 2 * updates.CHECK_SECONDS)["latest"], "0.9.1")

    def test_a_yanked_release_is_held_back_and_either_address_failing_leaves_what_it_last_said(self) -> None:
        """Holding a release is yanking it on PyPI: it is never named, no hour waited. PyPI out of reach keeps the
        releases last read and takes the notices; the notices out of reach keep theirs; neither read, nothing new."""
        notice = {"id": "moved", "below": "0.10.0", "text": "Words."}
        yanked = pypi_answer("0.9.0", "0.9.1", "1.0.0", yanked=("0.9.1", "1.0.0"))
        get = lambda url: yanked if url.endswith("/cad/") else {"notices": [notice]}  # noqa: E731
        self.assertEqual(updates.feed(get=get, now=1_000_000.0), {"latest": "0.9.0", "notices": [notice]})
        self.assertEqual(updates.feed(get=stand_in(None, notices=[]), force=True), {"latest": "0.9.0"},
                         "PyPI down: its release kept, notices taken")
        self.assertEqual(updates.feed(get=stand_in({"latest": "0.9.2"}, notices=False), force=True),
                         {"latest": "0.9.2"})
        self.just_read({"latest": "0.9.2", "notices": [notice]})
        self.assertEqual(updates.feed(get=stand_in({"latest": "0.9.3"}, notices=False), force=True)["notices"],
                         [notice], "the notices down: theirs kept")
        (self.tmp / updates.FILE).unlink()
        self.assertIsNone(updates.feed(get=stand_in(None, notices=[notice]), force=True),
                          "notices alone, no release ever read: nothing kept")
        self.assertIsNone(updates.feed(get=stand_in(None, notices=False), force=True))

    def test_cad_update_asks_pypi_s_index_for_the_newest_release_not_yanked_and_keeps_nothing(self) -> None:
        """PyPI's index page for cad (PEP 691), the page uv resolves from: each file by name, with ``yanked`` (false,
        true, or the reason). A release is one with a file not yanked; a file that is no release's (a pre-release, a
        version of four parts, another project's name) is none."""
        asked: list[str] = []
        answer = lambda found: lambda url: asked.append(url) or found  # noqa: E731
        file = lambda name, yanked=False: {"filename": name, "yanked": yanked}  # noqa: E731
        files = [file("cad-0.11.11-py3-none-any.whl"), file("cad-0.11.11.tar.gz"),
                 file("cad-0.12.0-py3-none-any.whl"), file("cad-0.12.0.tar.gz", "the sdist alone taken back"),
                 file("cad-0.12.1-py3-none-any.whl", True), file("cad-0.12.1.tar.gz", "a bad release"),  # all yanked
                 file("cad-0.13.0rc1-py3-none-any.whl"), file("cad-0.9.9.1.tar.gz"),  # no plain X.Y.Z
                 file("cad-1.1.2.tar.gz", "This project changed hands"), file("cad-1.0.zip", True),
                 file("cadgen-9.9.9-py3-none-any.whl"), file("cad_server-9.9.9.tar.gz"), {"filename": 7}, "words",
                 {"filename": "cad-0.12.3-cp314-cp314-win_amd64.whl"}]  # no `yanked`: not yanked
        # On a computer that takes a Windows x86_64 wheel (``here``; elsewhere the next test).
        self.enterContext(mock.patch.object(updates, "here", return_value=("windows", "x86_64")))
        self.assertEqual(updates.pypi(get=answer({"meta": {"api-version": "1.4"}, "name": "cad", "files": files})),
                         {"latest": "0.12.3"})
        self.assertEqual(asked, ["https://pypi.org/simple/cad/"])
        self.assertEqual(updates.pypi(get=answer({"files": [*files, file("cad-1.0.0.zip")]})), {"latest": "1.0.0"},
                         "a new major version as any release")
        self.assertEqual(updates.pypi(get=answer(pypi_answer("0.9.0", "0.9.1", yanked=("0.9.1",)))),
                         {"latest": "0.9.0"}, "the newest yanked: the newest that is not")
        for found in (None, {}, [], {"files": None}, {"files": []}, {"files": [file("cad-0.9.1.tar.gz", True)]},
                      {"info": {"version": "0.9.1"}, "releases": {"0.9.1": [file("cad-0.9.1.tar.gz")]}}):
            with self.subTest(found=found):
                self.assertIsNone(updates.pypi(get=answer(found)))
        self.environment({updates.PYPI_ENV: "http://127.0.0.1:9/pypi/"})
        updates.pypi(get=answer(None))
        self.assertEqual(asked[-1], "http://127.0.0.1:9/pypi/cad/", "a test's stand-in")
        self.assertFalse((self.tmp / updates.FILE).exists(), "the kept file untouched")

    def test_a_release_is_named_where_it_has_a_file_this_computer_can_take(self) -> None:
        """A release's wheels, one a system, reach PyPI one after another: until this computer's is there, or where
        the upload stopped before it, the release is not named here, where uv could not take it. A wheel for any
        system and a source archive are anyone's; a tag of a form not read here is taken for one this computer can
        take, and so is every file where the computer is not known."""
        file = lambda name: {"filename": name, "yanked": False}  # noqa: E731
        files = [file("cad-0.11.22-py3-none-any.whl"), file("cad-0.12.0-py3-none-macosx_11_0_arm64.whl"),
                 file("cad-0.12.0-py3-none-macosx_11_0_x86_64.whl"),
                 file("cad-0.12.0-py3-none-manylinux_2_28_aarch64.whl")]
        answer = lambda url: {"files": files}  # noqa: E731
        for computer, latest in ((("darwin", "arm64"), "0.12.0"), (("darwin", "x86_64"), "0.12.0"),
                                 (("linux", "arm64"), "0.12.0"), (("linux", "x86_64"), "0.11.22"),
                                 (("windows", "x86_64"), "0.11.22"), (None, "0.12.0")):
            with self.subTest(computer=computer):
                self.assertEqual(updates.pypi(get=answer, computer=computer), {"latest": latest})
        files.append(file("cad-0.12.0-py3-none-win_amd64.whl"))
        self.assertEqual(updates.pypi(get=answer, computer=("windows", "x86_64")), {"latest": "0.12.0"},
                         "its own wheel there")
        with mock.patch.object(updates, "here", return_value=("linux", "x86_64")):
            self.assertEqual(updates.pypi(get=answer), {"latest": "0.11.22"}, "this computer's, by default")
        for name, computer, taken in (
                ("cad-1.0.0.tar.gz", ("linux", "x86_64"), True),
                ("cad-1.0.0-py3-none-any.whl", ("windows", "arm64"), True),
                ("cad-1.0.0-py3-none-manylinux_2_28_x86_64.whl", ("linux", "x86_64"), True),
                ("cad-1.0.0-py3-none-musllinux_1_2_x86_64.whl", ("linux", "x86_64"), True),
                ("cad-1.0.0-py3-none-manylinux2014_aarch64.manylinux_2_17_aarch64.whl", ("linux", "arm64"), True),
                ("cad-1.0.0-py3-none-manylinux_2_28_x86_64.whl", ("linux", "arm64"), False),
                ("cad-1.0.0-py3-none-manylinux_2_28_x86_64.whl", ("darwin", "x86_64"), False),
                ("cad-1.0.0-py3-none-macosx_11_0_universal2.whl", ("darwin", "arm64"), True),
                ("cad-1.0.0-py3-none-macosx_11_0_arm64.whl", ("darwin", "x86_64"), False),
                ("cad-1.0.0-py3-none-win_amd64.whl", ("windows", "x86_64"), True),
                ("cad-1.0.0-py3-none-win_amd64.whl", ("windows", "arm64"), False),
                ("cad-1.0.0-py3-none-win32.whl", ("windows", "x86"), True),
                ("cad-1.0.0-py3-none-freebsd_14_0_amd64.whl", ("linux", "x86_64"), True),  # a form not read here
                ("cad-1.0.0-py3-none-win_amd64.whl", None, True)):
            with self.subTest(name=name, computer=computer):
                self.assertEqual(updates.takes(name, computer), taken)
        for system, machine, found in (
                ("linux", "x86_64", ("linux", "x86_64")), ("linux", "aarch64", ("linux", "arm64")),
                ("darwin", "arm64", ("darwin", "arm64")), ("darwin", "x86_64", ("darwin", "x86_64")),
                ("win32", "AMD64", ("windows", "x86_64")), ("win32", "ARM64", ("windows", "arm64")),
                ("linux", "riscv64", None), ("freebsd14", "amd64", None)):
            with self.subTest(system=system, machine=machine), mock.patch.object(updates.sys, "platform", system), \
                    mock.patch("platform.machine", return_value=machine):
                self.assertEqual(updates.here(), found)

    def test_pypi_is_read_from_a_stand_in_as_the_index_s_json_and_never_waited_on_past_its_bound(self) -> None:
        import http.server

        quiet, hold = threading.Event(), threading.Event()
        accepted: list[str | None] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - http.server's name
                if self.path.startswith("/slow/"):
                    quiet.set()
                    hold.wait(30)
                accepted.append(self.headers.get("Accept"))
                body = json.dumps(pypi_answer("0.9.3")).encode()
                self.send_response(200)
                self.send_header("Content-Type", updates.INDEX_JSON)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(hold.set)  # first: the slow request let go
        self.environment({updates.PYPI_ENV: f"http://127.0.0.1:{server.server_port}/pypi"})
        self.assertEqual(updates.pypi(), {"latest": "0.9.3"})
        self.assertEqual(accepted, ["application/vnd.pypi.simple.v1+json"], "asked for as the index's JSON (PEP 691)")
        self.assertIsNone(updates._get_within(f"http://127.0.0.1:{server.server_port}/slow/cad/", 0.2))
        self.assertTrue(quiet.is_set(), "asked, and given up on")

    def test_the_feed_is_asked_for_as_cad(self) -> None:
        """The request names cad, the product (``apps/api`` keys nothing on it)."""
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'{"latest": "0.9.1"}'
        with mock.patch("urllib.request.urlopen", return_value=response) as opened:
            self.assertEqual(updates._get("http://127.0.0.1:9/v1/releases"), {"latest": "0.9.1"})
        request = opened.call_args.args[0]
        self.assertEqual((request.get_header("User-agent"), request.get_header("Accept")), ("cad", "application/json"))

    def test_what_is_kept_is_read_for_what_this_cad_knows(self) -> None:
        self.assertEqual(updates.parse_feed({"latest": "1.2.3", "minimum": {"claude-directory": "1.0.0"}, "notices": [],
                                             "lines": {"0": "0.12.3", "1": "1.2.3"}}),  # a release before's: left out
                         {"latest": "1.2.3"})
        for broken in (None, [], {}, {"latest": "v1.2.3"}, {"latest": 1}, {"lines": {"0": "0.12.0"}}):
            with self.subTest(broken=broken):
                self.assertIsNone(updates.parse_feed(broken))

    def test_the_newest_release_is_kept_in_a_file_of_its_own(self) -> None:
        answer = {"latest": "1.4.0"}
        self.assertEqual(updates.feed(get=stand_in(answer), now=1_000_000.0), answer)
        kept = json.loads((self.tmp / updates.FILE).read_text(encoding="utf-8"))
        self.assertEqual(kept, {"checked": 1_000_000.0, "feed": answer}, "kept in a file of its own")
        self.assertEqual(updates.feed(fetch=False), answer)
        # What 0.11.12 to 0.11.18 kept there, with each major's newest: read for its newest alone.
        self.just_read({"latest": "0.11.18", "lines": {"0": "0.11.18"}})
        self.assertEqual(updates.feed(fetch=False), {"latest": "0.11.18"})
        self.assertEqual(updates.feed(get=stand_in({"latest": "0.11.19"}, notices=False), force=True),
                         {"latest": "0.11.19"}, "PyPI read, the notices out of reach")

    def test_the_feed_is_kept_where_no_earlier_release_reads_it(self) -> None:
        """Releases 0.10.0 to 0.11.11 keep their feed (``/v1/versions``'s) in ``versions.json`` in the same state
        folder, and read it while a computer is carried over: this build's answer, which may name 0.12.0 or later, is
        kept in a file of its own, and that one is neither read nor written."""
        self.assertEqual(updates.FILE, "releases.json")
        theirs = json.dumps({"checked": 5.0, "feed": {"latest": "0.11.11"}, "dismissed": "0.11.10"})
        (self.tmp / "versions.json").write_text(theirs, encoding="utf-8")
        self.assertIsNone(updates.feed(fetch=False), "theirs is not read")
        answer = {"latest": "1.0.0"}
        self.assertEqual(updates.feed(get=stand_in(answer), now=1_000_000.0), answer)
        self.assertEqual((self.tmp / "versions.json").read_text(encoding="utf-8"), theirs, "nor written")
        self.assertEqual(json.loads((self.tmp / updates.FILE).read_text(encoding="utf-8"))["feed"], answer)

    def test_nothing_is_checked_when_turned_off_in_ci_or_for_a_development_build(self) -> None:
        from cad._update import check as update_check

        self.just_read(FEED)
        for values in ({"CAD_UPDATE_CHECK": "0"}, {"CI": "true"}, {"CAD_INSTALLATION_VERSION": "0.8.1-dev.1"}):
            with self.subTest(values=values), mock.patch.dict(os.environ, values), \
                    mock.patch.object(time, "time", return_value=time.time() + 2 * updates.CHECK_SECONDS):
                asked: list[str] = []
                started: list[list[str]] = []
                updates.feed(get=asked.append)
                self.assertEqual((asked, update_check.begin(start=started.append), started), ([], False, []))

    def test_the_hour_is_taken_once_and_what_was_read_is_kept(self) -> None:
        """``claim``: due an hour after the last ask (or never asked), taken by one, then not due within the hour;
        the feed as last read kept as it was, for the check to read again."""
        path = self.tmp / updates.FILE
        self.assertTrue(updates.due(now=1_000.0, path=path), "never asked: due")
        self.assertTrue(updates.claim(now=1_000.0, path=path))
        self.assertFalse(updates.claim(now=1_000.0 + updates.CHECK_SECONDS - 1, path=path), "within the hour")
        self.assertFalse(updates.due(now=1_000.0 + updates.CHECK_SECONDS - 1, path=path))
        path.write_text(json.dumps({"checked": 1_000.0, "feed": FEED}), encoding="utf-8")
        self.assertTrue(updates.claim(now=1_000.0 + updates.CHECK_SECONDS, path=path), "an hour on")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                         {"checked": 1_000.0 + updates.CHECK_SECONDS, "feed": FEED})
        self.assertEqual(updates.asked(path=path), 1_000.0 + updates.CHECK_SECONDS)

    def test_no_command_reads_the_feed_or_says_a_newer_release_is_out(self) -> None:
        # A server reads the feed, in the background, for cad's own update, which is silent: no command reads it, and
        # none says a newer release is out, `cad --version` included. (Telemetry's notice is not this test's.)
        self.environment({"DO_NOT_TRACK": "1"})
        self.just_read({"latest": "9.9.9"})
        for argv in (["telemetry"], ["--version"]):
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(argv=argv), mock.patch.object(updates, "_get") as get, \
                    mock.patch.object(updates, "_get_within") as asked, contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                self.assertEqual(cadgen_main(argv), 0)
                get.assert_not_called()
                asked.assert_not_called()
                self.assertEqual(err.getvalue(), "")
                self.assertNotIn("9.9.9", out.getvalue())


if __name__ == "__main__":
    unittest.main()
