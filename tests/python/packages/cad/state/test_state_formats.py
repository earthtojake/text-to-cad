"""The files this program keeps in the state folder, the library and the settings, are read and written by processes
of every release at once: a field renamed, removed or retyped is a field a release that has not updated loses or
misreads. So their format is frozen: ``golden/library.json`` and ``golden/settings.json`` are those files as this
release writes them, and a change here that makes either differ fails. Adding a field is allowed: a test that
says so is changed with it, in the same commit, and the file a release before it read still reads."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.support.paths import add_sources

add_sources()

from cad._engine.ids import derived_id, file_id  # noqa: E402
from cad._telemetry import recorder as analytics
from cad._state import background, community, grid, language, navigation, remote, theme
from cad._update import notices
from cad._share import sharing
from cad._viewer import whats_new
from cad._update import auto as auto_update  # noqa: E402
from cad._state import library as library_module  # noqa: E402
from cad._state.library import Library  # noqa: E402
from cad._state.settings import read_section, update_section, write_section  # noqa: E402
from cad._viewer.projects import Projects  # noqa: E402

GOLDEN = Path(__file__).resolve().parent / "golden"
# A document's id on the remote, as a push's and a clone's record keep it.
PUSHED, CLONED = "0a1b2c3d-0000-4000-8000-00000000000a", "0a1b2c3d-0000-4000-8000-00000000000c"
NOW = 1_764_000_000.0


def typed(value: Any) -> Any:
    """``value`` with each leaf paired with its JSON type, so 1 is not 1.0 and "1" is not 1 where files are compared."""
    if isinstance(value, dict):
        return {key: typed(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [typed(item) for item in value]
    return [type(value).__name__, value]


class _Folders(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="formats-")))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state, self.cache, self.work = self.tmp / "state", self.tmp / "cache", self.tmp / "work"
        for folder in (self.state, self.cache, self.work):
            folder.mkdir()
        # The settings' and the library's files are the ones of this folder, as each module finds them.
        patch = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.state), "CAD_CACHE_DIR": str(self.cache),
                                             "CAD_RUNTIME_DIR": str(self.tmp / "engine")})
        patch.start()
        self.addCleanup(patch.stop)


class LibraryFormatTest(_Folders):
    """``golden/library.json``: the library with every field it holds, the folder it was made in, and each file's id,
    written as ``<work>``, ``<id:name>`` and ``<id:project>``."""

    def setUp(self) -> None:
        super().setUp()
        self.names = {"arm": self.work / "arm.xbf", "plate": self.work / "plate.xbf", "copy": self.work / "copy.xbf",
                      "named": self.work / "named.xbf", "project": self.work / "project"}
        self.names["project"].mkdir()
        for name, path in self.names.items():
            if name != "project":
                path.write_bytes(b"x")
        self.ids = {"<id:project>": derived_id(str(self.names["project"])),
                    **{f"<id:{name}>": file_id(str(path)) for name, path in self.names.items() if name != "project"}}

    def normalised(self, value: Any) -> Any:
        """``value`` of the file this run wrote, with this run's ids and folder named as the golden file names them."""
        if isinstance(value, dict):
            return {self.normalised(key): self.normalised(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.normalised(item) for item in value]
        if isinstance(value, str):
            for placeholder, ident in self.ids.items():
                value = value.replace(ident, placeholder)
            if value.startswith(str(self.work)):
                value = "<work>" + value[len(str(self.work)):].replace(os.sep, "/")
        return value

    def made(self, value: Any) -> Any:
        """``value`` of the golden file, with its placeholders made into this run's folder and ids."""
        if isinstance(value, dict):
            return {self.made(key): self.made(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.made(item) for item in value]
        if isinstance(value, str):
            for placeholder, ident in self.ids.items():
                value = value.replace(placeholder, ident)
            if value.startswith("<work>"):
                value = str(self.work) + value[len("<work>"):].replace("/", os.sep)
        return value

    def golden(self) -> Any:
        return json.loads((GOLDEN / "library.json").read_text(encoding="utf-8"))

    def test_the_library_is_written_as_the_golden_file_holds_it(self) -> None:
        library = Library(clock=lambda: NOW)
        projects = Projects(library)
        projects.add(str(self.names["project"]))
        library.opened(self.names["arm"])
        with mock.patch.object(library_module, "reaching", lambda given, path: given if given != path else None):
            library.opened(self.names["named"], reached=str(self.work / "linked" / "named.xbf"))
        library.pin(self.names["arm"], True)
        plate, copy = str(self.names["plate"]), str(self.names["copy"])

        def known(data: dict[str, Any]) -> None:
            for path in (plate, copy):
                data["files"].setdefault(file_id(path), {"path": path, "created": NOW})

        library.update(known)
        with mock.patch.object(sharing.time, "time", lambda: NOW):  # when a push's or a clone's entry is made
            self.assertEqual(sharing.change({"remote": sharing.remote_record(
                plate, "https://cad.fun", PUSHED, "plate.xbf", "5" * 64)})["ok"], True)
            cloned = sharing.link_of(f"https://cad.fun/p/{CLONED}")
            self.assertEqual(sharing.change({"origin": sharing.origin_record(cloned, copy, name="copy.xbf")})["ok"], True)
        written = json.loads((self.state / "library.json").read_text(encoding="utf-8"))
        self.assertEqual(typed(self.normalised(written)), typed(self.golden()))
        # Entries are keyed by the ids of the paths they are of, and the file is this release's schema.
        self.assertEqual((written["schema"], sorted(written)), (1, ["files", "projects", "schema"]))

    def test_a_push_an_earlier_build_kept_reads_still_and_names_no_document(self) -> None:
        """A build before this protocol kept a push as the remote of its day answered it: a 22-character id, a counted
        ``revision`` and the ``share`` made of it. The entry reads, its name is the file's name on the remote still,
        and its ids are no document's of this release's remote: no link names it, and a push commits by its name."""
        golden = self.made(self.golden())
        plate = file_id(str(self.names["plate"]))
        before = {"id": "P" * 22, "name": "parts/plate.xbf", "revision": 2,
                  "share": {"id": "S" * 22, "link": f"https://cad.fun/p/{'S' * 22}"}}
        golden["files"][plate]["remote"]["https://cad.fun"] = before
        (self.state / "library.json").write_text(json.dumps(golden), encoding="utf-8")
        self.assertEqual(sharing.pushed(str(self.names["plate"]), "https://cad.fun"), before)
        self.assertIsNone(sharing.link_of(before["share"]["link"]))
        self.assertEqual(sharing.pushed_as(sharing.Link("https://cad.fun", PUSHED)), [])
        # This release's push of the file keeps its own record in the entry's place, every other field as it was.
        with mock.patch.object(sharing.time, "time", lambda: NOW):
            self.assertEqual(sharing.change({"remote": sharing.remote_record(
                str(self.names["plate"]), "https://cad.fun", PUSHED, "parts/plate.xbf", "5" * 64)})["ok"], True)
        kept = Library().read()["files"][plate]
        self.assertEqual((kept["remote"], kept["path"], kept["created"]),
                         ({"https://cad.fun": {"id": PUSHED, "name": "parts/plate.xbf", "version": "5" * 64}},
                          str(self.names["plate"]), NOW))

    def test_the_golden_file_reads(self) -> None:
        golden = self.made(self.golden())
        (self.state / "library.json").write_text(json.dumps(golden), encoding="utf-8")
        library = Library()
        self.assertEqual(typed(library.read()), typed(golden))
        arm = library.read()["files"][file_id(str(self.names["arm"]))]
        self.assertEqual((arm["path"], arm["pinned"]), (str(self.names["arm"]), True))
        self.assertEqual(library.path_of(file_id(str(self.names["named"]))), str(self.names["named"]))
        self.assertEqual(library.read()["files"][file_id(str(self.names["plate"]))]["remote"]["https://cad.fun"],
                         {"id": PUSHED, "name": "plate.xbf", "version": "5" * 64})
        self.assertEqual(library.read()["files"][file_id(str(self.names["copy"]))]["origin"],
                         {"link": f"https://cad.fun/p/{CLONED}", "owned": True, "id": CLONED, "name": "copy.xbf"})
        # The file this computer pushed as a document is found by the document's link: what a delete of it drops.
        self.assertEqual([sharing.pushed_as(sharing.link_of(f"https://cad.fun/p/{ident}")) for ident in (PUSHED, CLONED)],
                         [[str(self.names["plate"])], []])
        # A change that leaves it as it is writes nothing; another keeps every field it does not change.
        before = (self.state / "library.json").stat().st_mtime_ns
        library.update(lambda data: None)
        self.assertEqual((self.state / "library.json").stat().st_mtime_ns, before)
        ident = file_id(str(self.names["arm"]))
        library.opened(self.names["arm"])
        again = json.loads((self.state / "library.json").read_text(encoding="utf-8"))
        again_arm, golden_arm = again["files"].pop(ident), golden["files"].pop(ident)
        self.assertEqual(typed(again), typed(golden))
        self.assertEqual(typed({**again_arm, "opened": 0.0}), typed({**golden_arm, "opened": 0.0}))


class SettingsFormatTest(_Folders):
    """``golden/settings.json``: the settings with every section each module writes, as it writes it."""

    def test_the_settings_are_written_as_the_golden_file_holds_them(self) -> None:
        language.change({"locale": "ja"})
        background.change({"mode": "dark"})
        navigation.change({"gizmo": "cube"})
        grid.change({"show": False})
        community.change({"discord": False})
        theme.change({"mode": "dark"})
        whats_new.change({"seen": ["0.11"]}, release="0.11")
        notices.dismiss({"dismissed": ["abc-1"]})
        auto_update.change(False)
        auto_update.change_plugin(True, note=False)
        remote.change("https://cad.example:8443/")
        with mock.patch.object(sharing, "now", lambda: "2026-12-01T10:00:00Z"):
            sharing.change({"set": "off"})
            sharing.change({"agree": True})
        with mock.patch.object(analytics.time, "time", lambda: NOW), \
                mock.patch.object(analytics.uuid, "uuid4", lambda: "11111111-2222-4333-8444-555555555555"):
            analytics.choose(True, by="cli")
        written = json.loads((self.state / "settings.json").read_text(encoding="utf-8"))
        golden = json.loads((GOLDEN / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(typed(written), typed(golden))

    def test_the_golden_file_reads(self) -> None:
        shutil.copy(GOLDEN / "settings.json", self.state / "settings.json")
        self.assertEqual(language.read(), {"locale": "ja"})
        self.assertEqual(background.read(), {"mode": "dark"})
        self.assertEqual(navigation.read(), {"gizmo": "cube"})
        self.assertEqual(grid.read(), {"show": False})
        self.assertEqual(community.read(), {"donate": True, "discord": False})
        self.assertEqual(theme.read(), {"mode": "dark"})
        self.assertEqual(whats_new.read(release="0.12")["seen"], ["0.11"])
        self.assertEqual(notices.dismissed(), {"dismissed": ["abc-1"]})
        self.assertEqual(auto_update.switches()["on"], False)
        self.assertTrue(auto_update.plugin_switch() is True)
        self.assertEqual(remote.read(), {"url": "https://cad.example:8443"})
        self.assertEqual(sharing.settings(), {"on": False, "agreed": True})
        self.assertEqual(analytics.status(keep=False, probe=False, env={})["id"], "11111111-2222-4333-8444-555555555555")

    def test_a_telemetry_no_owes_a_deletion_as_the_golden_files_fields_do(self) -> None:
        with mock.patch.object(analytics.time, "time", lambda: NOW), \
                mock.patch.object(analytics.uuid, "uuid4", lambda: "11111111-2222-4333-8444-555555555555"):
            analytics.choose(True, by="cli")
            analytics.choose(False, by="cli", forget=lambda ident: False)
        self.assertEqual(typed(read_section("telemetry")), typed({
            "choice": "off", "disclosure": 1, "by": "cli", "decidedAt": NOW,
            "forget": ["11111111-2222-4333-8444-555555555555"]}))

    def test_what_a_release_does_not_know_stays_in_the_file(self) -> None:
        future = {"background": {"mode": "dark", "tint": "#123456"}, "language": {"locale": "ja", "region": "JP"},
                  "telemetry": {"choice": "on", "disclosure": 1, "by": "cli", "decidedAt": NOW,
                                "id": "11111111-2222-4333-8444-555555555555", "cohort": 7},
                  "tomorrow": {"on": True}}
        (self.state / "settings.json").write_text(json.dumps(future), encoding="utf-8")
        background.change({"mode": "light"})
        language.change({"locale": None})
        analytics.choose(True, by="app")
        grid.change({"show": True})
        write_section("share", {"on": False})
        update_section("whats_new", lambda kept: {**kept, "seen": []})
        found = json.loads((self.state / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(found["background"], {"mode": "light", "tint": "#123456"})
        self.assertEqual(found["language"], {"region": "JP"})
        self.assertEqual((found["telemetry"]["cohort"], found["telemetry"]["by"]), (7, "app"))
        self.assertEqual(found["tomorrow"], {"on": True})


if __name__ == "__main__":
    unittest.main()
