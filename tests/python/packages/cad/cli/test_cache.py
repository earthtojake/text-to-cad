"""``cad cache dir | prune | clean`` (``cad._cli.cache``): where cad's cache is; what no file and no release
needs removed (environments of other releases, the release folders of 0.11.11 and earlier but the current one, a
file's folder once its file is gone, or once unwritten for a month where its note names no file, the meshes kept by
geometry past their cap, the least recently used first, and, asked by a person, cad's releases in uv's cache and the
``cad.exe`` files its update moved aside); all of it removed, refused while a server runs; and the server's own
tidying of other releases' folders as it starts. The state folder is never touched, nor a folder a process runs from,
nor a file's folder while it is being shared, and each says what it removed and the disk that freed."""

from __future__ import annotations

import io
import json
import os
import re
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

from cad._engine.previous import version  # noqa: E402
from cad._envs import base
from cad._compat.bridge import installations, releases
from cad._cli import cache  # noqa: E402

OTHER = "0.11.9"
MB = 1024 * 1024


def _run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cache.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CacheTest(unittest.TestCase):
    def setUp(self) -> None:
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name).resolve()
        self.state, self.cache = self.root / "state", self.root / "cache"
        (self.root / "engine").mkdir(mode=0o700)
        environment = mock.patch.dict("os.environ", {"CAD_STATE_DIR": str(self.state), "CAD_CACHE_DIR": str(self.cache),
                                                     "CAD_RUNTIME_DIR": str(self.root / "engine")})
        environment.start()
        self.addCleanup(environment.stop)

    def environment(self, key: str, release: str | None, size: int = 4096) -> Path:
        env = base.folder() / key
        python = base.interpreter(env)
        python.parent.mkdir(parents=True)
        python.write_bytes(b"p" * size)
        marker = {"schema": base.SCHEMA, "key": key, **({} if release is None else {"inputs": {"release": release}})}
        (env / base.MARKER).write_text(json.dumps(marker), encoding="utf-8")
        return env

    def release(self, name: str) -> Path:
        folder = releases.root() / name
        python, command = base.interpreter(folder), releases.console(folder)
        python.parent.mkdir(parents=True)
        for path in (python, command):
            path.write_text("", encoding="utf-8")
        return folder

    def data(self) -> list[Path]:
        """The data a cache command never touches: a document the engine keeps in the cache folder, its record, and
        another program's folder there."""
        kept = [self.cache / "documents" / "11111111-1111-5111-8111-111111111111" / "document.xbf",
                self.state / "documents" / "11111111-1111-5111-8111-111111111111" / "document.json",
                self.state / "settings.json", self.cache / "objects" / "ab" / "theirs"]
        for path in kept:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}", encoding="utf-8")
        return kept

    def test_dir_says_where_the_cache_is(self) -> None:
        self.assertEqual(_run("dir"), (0, f"{self.cache}\n", ""))

    def test_prune_removes_what_this_release_cannot_use_and_says_what_that_freed(self) -> None:
        mine, theirs = self.environment("mine0000", version()), self.environment("theirs00", OTHER, 2 * 1024 * 1024)
        unmarked = base.folder() / "making00"  # an environment being made: no marker yet, no release to judge by
        unmarked.mkdir()
        old, current, running = self.release(OTHER), self.release("0.11.10"), self.release("0.11.8")
        installations.register("0.11.10", (str(releases.console(current)), str(base.interpreter(current)), str(current)))
        installations.point("0.11.10")
        kept = self.data()
        with mock.patch.object(releases, "running", side_effect=lambda path, **_: Path(path) == running):
            code, out, err = _run("prune")
            again = _run("prune")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines(), [
            f"removed {theirs} (an environment of cad {OTHER})",
            f"removed {old} (cad {OTHER}, of the layout of 0.11.11 and earlier)",
            f"kept {current}: the release 0.11.11 and earlier start (installations/current)",
            f"kept {running}: a process runs from it",
            "2 removed, 2.0 MB freed"])
        self.assertFalse(theirs.exists() or old.exists())
        self.assertTrue(all(path.exists() for path in (mine, unmarked, current, running, *kept)))
        self.assertEqual(again, (0, f"kept {current}: the release 0.11.11 and earlier start "
                                            f"(installations/current)\nkept {running}: a process runs from it\n"
                                            "nothing removed\n", ""))

    def test_prune_also_removes_on_windows_what_cad_s_update_moved_aside_but_never_while_one_is_underway(self):
        """Each ``cad.exe`` the update moved aside in uv's bin folder and could not remove then (``auto_update.tidy``),
        said; nothing while an update is underway."""
        from cad._update import auto as auto_update

        theirs = self.environment("theirs00", OTHER, MB)
        moved = str(self.root / "bin" / ".cad-12.exe.old")
        record = self.state / auto_update.RECORD
        auto_update._keep(record, {"release": "0.0.4", "from": version(), "at": time.time(), "beat": time.time(),
                                   "outcome": "underway", "phase": "switching"})
        with mock.patch.object(auto_update, "tidy", return_value=[moved]) as tidy:
            code, out, err = _run("prune")
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(out.splitlines(), [f"removed {theirs} (an environment of cad {OTHER})",
                                                "1 removed, 1.0 MB freed"])
            tidy.assert_not_called()
            record.unlink()
            self.assertEqual(_run("prune")[1].splitlines(),
                             [f"removed {moved} (a cad command cad's update moved aside)", "1 removed, 0 B freed"])
        self.assertEqual(_run("clean")[1], "nothing removed\n", "clean is the cache's alone")

    def test_clean_is_refused_while_a_server_runs_and_removes_all_of_the_cache_after(self) -> None:
        from cad._engine import client

        env, other = self.environment("mine0000", version()), self.environment("theirs00", OTHER)
        (base.folder() / "mine0000.lock").write_text("", encoding="utf-8")
        for name in ("pycache", "hulls", "homes"):
            (self.cache / name / "x").mkdir(parents=True)
        old = self.release(OTHER)
        kept = self.data()
        before = sorted(self.root.rglob("*"))
        server = mock.Mock()
        with mock.patch.object(client, "connect", return_value=server):
            self.assertEqual(_run("clean"), (1, "", "cad cache clean: the cad viewer is running, from cad's cache: run "
                                                    "`cad stop` first\n"))
        server.close.assert_called_once_with()
        self.assertEqual(sorted(self.root.rglob("*")), before, "nothing removed")
        code, out, err = _run("clean")
        self.assertEqual((code, err), (0, ""))
        for path in (env, other, self.cache / "pycache", self.cache / "hulls", self.cache / "homes", old):
            self.assertIn(f"removed {path} (", out)
            self.assertFalse(path.exists(), path)
        self.assertFalse(base.folder().exists(), "the environments' folder, its locks with it")
        self.assertTrue(out.endswith(" freed\n"), out)
        self.assertTrue(all(path.exists() for path in kept), "data and another program's folder stay")

    def note(self, name: str, *, gone: bool = False) -> Path:
        """A file of the work folder, its note written as the engine writes one (``library.Notes``, which names the
        file), and the file then deleted where ``gone``: its folder of the cache."""
        from cad._engine.ids import file_id
        from cad._state.library import Notes

        path = self.root / "work" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"solid")
        Notes(self.cache).count(path, 2)
        if gone:
            path.unlink()
        return self.cache / "documents" / file_id(path)

    @staticmethod
    def aged(folder: Path, days: float) -> None:
        """Every entry of ``folder``, and it, last read and written ``days`` ago."""
        when = time.time() - days * 86400
        for path in sorted(folder.rglob("*"), reverse=True) + [folder]:
            os.utime(path, (when, when))

    def test_prune_removes_a_files_folder_once_its_file_is_gone_and_one_naming_no_file_once_unused(self) -> None:
        """A note names its file (``library.Notes``): its folder goes once the file is gone, where its share's files
        are with it. One whose note names no file (an earlier build's), or with no note, goes
        once nothing in it was written for ``UNUSED_DAYS``. A file that is there keeps its folder, however old."""
        here, gone = self.note("here.stl"), self.note("gone.stl", gone=True)
        for name in ("stored.json", "checks/a.json"):
            (gone / name).parent.mkdir(parents=True, exist_ok=True)
            (gone / name).write_bytes(b"x" * 4096)
        self.aged(here, 400)
        earlier, fresh, bare = (self.cache / "documents" / ident for ident in (
            "22222222-2222-5222-8222-222222222222", "33333333-3333-5333-8333-333333333333",
            "44444444-4444-5444-8444-444444444444"))
        for folder in (earlier, fresh):  # a note of an earlier build: no path
            folder.mkdir(parents=True)
            (folder / "note.json").write_text(json.dumps({"schema": 1, "version": "1-2", "parts": 3}), encoding="utf-8")
        (bare / "checks").mkdir(parents=True)
        (bare / "checks" / "a.json").write_text("{}", encoding="utf-8")
        self.aged(earlier, cache.UNUSED_DAYS + 1)
        self.aged(bare, cache.UNUSED_DAYS + 1)
        self.aged(fresh, cache.UNUSED_DAYS - 1)
        theirs = self.cache / "documents" / "notes"  # no document's id: not cad's to judge
        theirs.mkdir(parents=True)
        code, out, err = _run("prune")
        self.assertEqual((code, err), (0, ""))
        lines = out.splitlines()
        named = f"what the cache kept of a file no note names, unwritten for {cache.UNUSED_DAYS} days"
        self.assertEqual(sorted(lines[:-1]), sorted([
            f"removed {gone} (what the cache kept of {self.root / 'work' / 'gone.stl'}, which is gone)",
            f"removed {earlier} ({named})", f"removed {bare} ({named})"]))
        self.assertRegex(lines[-1], r"^3 removed, \d+\.\d KB freed$")
        self.assertFalse(any(path.exists() for path in (gone, earlier, bare)))
        self.assertTrue(all(path.is_dir() for path in (here, fresh, theirs)))
        self.assertEqual(json.loads((here / "note.json").read_text(encoding="utf-8"))["path"],
                         str(self.root / "work" / "here.stl"), "a note names its file")
        self.assertEqual(_run("prune"), (0, "nothing removed\n", ""))

    def test_prune_holds_the_hulls_to_their_cap_the_least_recently_used_first(self) -> None:
        """The parts' hulls are held to ``HULL_BYTES``: past it the ones used longest ago go, used meaning read as well
        as written (``places.used``: a read sets a file's access time, its modification time kept, which a hull's reader
        does)."""
        import numpy as np

        from cad._engine import hulls
        from cad._state import places

        old, read, new = (self.cache / "hulls" / (letter * 64 + ".npz") for letter in "abc")
        old.parent.mkdir(parents=True)
        for path, days in ((old, 9), (read, 8), (new, 1)):
            hulls._write(path, [(np.zeros((4, 3), dtype=np.float32), np.zeros((2, 3), dtype=np.uint32))])
            when = time.time() - days * 86400
            os.utime(path, (when, when))
        written = read.stat().st_mtime_ns
        self.assertIsNotNone(hulls._read(read))  # read since it was written: its access time says it was used
        self.assertEqual((read.stat().st_mtime_ns, read.stat().st_atime > time.time() - 60), (written, True))
        places.used(self.root / "nowhere")  # a file gone meanwhile keeps nothing from going on
        disk = {path: cache._disk(os.lstat(path)) for path in (old, read, new)}  # as this system allots it
        self.assertEqual(cache.hulls()[1], sum(disk.values()), "every hull counted")
        cap = disk[read] + disk[new]  # room for the two used last
        with mock.patch.object(cache, "HULL_BYTES", cap):
            over, _held = cache.hulls()
            code, out, err = _run("prune")
        self.assertEqual([path for path, _disk in over], [old], "used longest ago first")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith("removed 1 hull last used "), out)
        freed, held = re.escape(cache.size(disk[old])), re.escape(cache.size(cap))
        self.assertRegex(out, rf"\({freed}\): the parts' hulls are held to {held}, the least recently used going "
                              rf"first\n1 removed, {freed} freed\n$")
        self.assertFalse(old.exists())
        self.assertTrue(read.is_file() and new.is_file())

    def test_prune_holds_the_reader_s_parts_and_the_pages_pieces_to_one_cap_and_removes_every_other_reader_s(self) -> None:
        """The parts' meshes this cad's reader keeps and what its viewer's pages keep beside them (``kept.Parts``,
        ``cad._viewer.derived``) are held to ``PARTS_BYTES`` together, the ones used longest ago going first whichever
        folder they are in; a folder of any other reader, and of the pages of another module, goes whole."""
        from cad._engine.render.kept import Parts, page_reader
        from cad._viewer import derived

        module = "ab" * 32
        reader = Parts()
        pages = derived.Store(module)
        self.assertTrue(reader.put("old-mesh", b"m" * 20000, {}) and reader.put("new-mesh", b"m" * 20000, {}))
        self.assertTrue(pages.put("mesh", "old@t", b"p" * 20000) and pages.put("structure", "new", b"p" * 20000))
        old_mesh, new_mesh = reader.path("old-mesh"), reader.path("new-mesh")
        old_piece, new_piece = pages.meshes.path("mesh/old@t"), pages.page.path("structure/new")
        for path, days in ((old_mesh, 9), (old_piece, 8), (new_mesh, 2), (new_piece, 1)):
            when = time.time() - days * 86400
            os.utime(path, (when, when))
        self.assertIsNotNone(pages.get("mesh", "old@t"))  # read since: used last of all
        others = [self.cache / "parts" / "another-reader", self.cache / "parts" / page_reader("cd" * 32)]
        for other in others:
            (other / "ab").mkdir(parents=True)
            (other / "ab" / "ab.part").write_bytes(b"m" * 4096)
        disk = {path: cache._disk(os.lstat(path)) for path in (old_mesh, new_mesh, old_piece, new_piece)}
        cap = disk[new_piece] + disk[old_piece]  # room for the two used last
        with mock.patch.object(cache, "PARTS_BYTES", cap), \
                mock.patch.object(cache, "_page_readers", return_value=[page_reader(module)]):
            going, over = cache.parts()
            code, out, err = _run("prune")
        self.assertEqual(sorted(path for path, _what, _kind in going), sorted(others))
        self.assertEqual([path for path, _disk in over], [old_mesh, new_mesh], "used longest ago first, of both folders")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"removed 2 part meshes ({cache.size(disk[old_mesh] + disk[new_mesh])}): the parts' meshes the "
                      f"stills and the viewer's pages keep are held to {cache.size(cap)}", out)
        self.assertFalse(any(path.exists() for path in (old_mesh, new_mesh, *others)))
        self.assertTrue(old_piece.is_file() and new_piece.is_file())

    def test_prune_keeps_the_meshes_another_install_that_meshes_alike_keeps_in_the_same_folders(self) -> None:
        """Installs of cad from wheels (``cad._libcad.SOURCES``) keep their meshes, the stills' and their pages', in
        the folders named by what decides the meshes' bytes (``mesh_format.meshed_by``): another release's, its
        library copied where this one's is linked, are the same folders, and prune keeps them, as it keeps the folder of
        their pages' structures, named by what decides a structure's bytes (``mesh_format.structured_by``); another
        mesher's, another structure number's, and what the pages of another module kept of an element's facts, it
        removes."""
        import cad._libcad
        from cad._engine import mesh_format
        from cad._engine.render.kept import Parts, page_reader
        from cad._viewer import assets, derived

        def install(sources: str, module: str, when: int):
            """An install of its own: its wheel's sources' digest, its page's module, its library's time."""
            library = self.root / f"libcad-{when}.so"
            library.write_bytes(b"the same library")
            os.utime(library, ns=(when, when))
            return [mock.patch.object(cad._libcad, "SOURCES", sources),
                    mock.patch.object(cad._libcad, "library", return_value=library),
                    mock.patch.object(assets, "page_module", return_value=module)]

        def under(patches, work):
            for patch in patches:
                patch.start()
            try:
                return work()
            finally:
                for patch in patches:
                    patch.stop()

        def keep(module: str):
            reader, pages = Parts(), derived.Store(module)
            self.assertTrue(reader.put(f"{module}-part", b"m" * 4096, {}))
            self.assertTrue(pages.put("mesh", f"{module}@t", b"p" * 4096))
            self.assertTrue(pages.put("fact", f"{module}/face/1", b"{}"))
            self.assertTrue(pages.put("structure", f"xbf:{module}:arm", b"{}"))
            return reader.folder, pages.meshes.folder, pages.page.folder, pages.structures.folder

        this = install("a" * 64, "ab" * 32, 10**18)
        native, meshes, facts, structures = under(this, lambda: keep("ab" * 32))
        theirs = under(install("b" * 64, "cd" * 32, 2 * 10**18), lambda: keep("cd" * 32))
        self.assertEqual(theirs[:2], (native, meshes), "one folder for each mesher's meshes, whichever install")
        self.assertEqual(theirs[3], structures, "one folder for the structures of one number, whichever module")
        self.assertNotEqual(native, meshes, "the library's meshes and the module's apart")
        self.assertEqual(theirs[2], self.cache / "parts" / page_reader("cd" * 32))
        with mock.patch.object(mesh_format, "MESHING", mesh_format.MESHING + 1):
            other = under(install("c" * 64, "ef" * 32, 3 * 10**18), lambda: keep("ef" * 32))
        self.assertTrue(set(other[:3]).isdisjoint({native, meshes, facts}))
        self.assertEqual(other[3], structures, "a structure is read on where only a mesh's bytes change")
        with mock.patch.object(mesh_format, "STRUCTURE", mesh_format.STRUCTURE + 1):
            renumbered = under(install("d" * 64, "ab" * 32, 4 * 10**18), lambda: keep("ab" * 32))
        self.assertEqual(renumbered[:3], (native, meshes, facts))
        self.assertNotEqual(renumbered[3], structures)
        self.assertEqual(under(this, lambda: _run("prune"))[0], 0)
        self.assertTrue(all(folder.is_dir() for folder in (native, meshes, facts, structures)),
                        "this install's and the shared")
        # (The renumbered install's module is this one's: its meshes are this install's, by the same names.)
        self.assertEqual(len(list(native.rglob("*.part"))), 2, "both modules' meshes of this mesher")
        self.assertEqual(len(list(meshes.rglob("*.part"))), 2, "both modules' pages' meshes of this mesher")
        self.assertEqual(len(list(structures.rglob("*.part"))), 3, "the three modules' structures of this number")
        self.assertFalse(any(folder.exists() for folder in (theirs[2], *other[:3], renumbered[3])),
                         "another module's facts, another mesher's, another structure number's")

    def test_prune_json_answers_in_one_document_by_kind_what_it_removed_and_freed_and_what_it_kept(self) -> None:
        """``prune --json``: one document and nothing else -- by kind (``KINDS``) the paths removed and the disk that
        freed, the disk freed in all, what came of uv's cache, and each path kept, of which kind and why -- of the
        removal the text says, a ``cad.exe`` cad's update moved aside (``aside``) among them."""
        from cad._update import auto as auto_update

        moved = str(self.root / "bin" / ".cad-12.exe.old")
        mine, theirs = self.environment("mine0000", version()), self.environment("theirs00", OTHER, 2 * 1024 * 1024)
        old, current, running = self.release(OTHER), self.release("0.11.10"), self.release("0.11.8")
        base.interpreter(old).write_bytes(b"p" * 4096)
        installations.register("0.11.10", (str(releases.console(current)), str(base.interpreter(current)), str(current)))
        installations.point("0.11.10")
        gone = self.note("gone.stl", gone=True)
        unused = self.cache / "documents" / "22222222-2222-5222-8222-222222222222"  # no note: an earlier build's
        (unused / "checks").mkdir(parents=True)
        (unused / "checks" / "a.json").write_text("{}", encoding="utf-8")
        self.aged(unused, cache.UNUSED_DAYS + 1)
        here = self.note("here.step")
        hull = self.cache / "hulls" / ("a" * 64 + ".npz")
        hull.parent.mkdir(parents=True)
        hull.write_bytes(b"h" * 8192)
        disk = cache._disk(os.lstat(hull))
        another = self.cache / "parts" / "another-reader"  # the parts another libcad meshed
        (another / "ab").mkdir(parents=True)
        (another / "ab" / "ab.part").write_bytes(b"m" * 4096)
        stills = here / "stills"  # a whole-file read an earlier release kept for its stills
        stills.mkdir()
        (stills / "a.still").write_bytes(b"s" * 4096)
        with mock.patch.object(releases, "running", side_effect=lambda path, **_: Path(path) == running), \
                mock.patch.object(cache, "HULL_BYTES", 0), \
                mock.patch.object(cache, "_reader", return_value="this-reader"), \
                mock.patch.object(auto_update, "tidy", side_effect=[[moved], []]), \
                mock.patch.object(auto_update, "tidy_cache", side_effect=[auto_update.CLEANED, None]):
            code, out, err = _run("prune", "--json")
            again = _run("prune", "--json")
        self.assertEqual((code, err), (0, ""))
        [line] = out.splitlines()
        answer = json.loads(line)
        self.assertEqual(list(answer), ["ok", "removed", "freed", "uv", "kept"])
        self.assertTrue(answer["ok"])
        self.assertEqual({kind: found["paths"] for kind, found in answer["removed"].items()}, {
            "environments": [str(theirs)], "releases": [str(old)], "gone": [str(gone)], "unused": [str(unused)],
            "hulls": [str(hull)], "parts": [str(another), str(stills)], "aside": [moved]})
        self.assertEqual(answer["uv"], "cleaned", "what came of uv's cache")
        self.assertGreaterEqual(answer["removed"]["environments"]["freed"], 2 * 1024 * 1024)
        self.assertEqual(answer["removed"]["hulls"]["freed"], disk)
        self.assertTrue(all(found["freed"] > 0 for kind, found in answer["removed"].items() if kind != "aside"),
                        answer)
        self.assertEqual(answer["freed"], sum(found["freed"] for found in answer["removed"].values()))
        kept = [{"path": str(current), "kind": "releases",
                 "why": "the release 0.11.11 and earlier start (installations/current)"},
                {"path": str(running), "kind": "releases", "why": "a process runs from it"}]
        self.assertEqual(answer["kept"], kept)
        self.assertFalse(any(path.exists() for path in (theirs, old, gone, unused, hull, another, stills)))
        self.assertTrue(all(path.exists() for path in (mine, current, running, here)))
        self.assertEqual((again[0], again[2]), (0, ""))
        self.assertEqual(json.loads(again[1]), {
            "ok": True, "removed": {kind: {"paths": [], "freed": 0} for kind in cache.KINDS}, "freed": 0, "uv": None,
            "kept": kept})

    def test_prune_json_names_what_it_could_not_remove_and_fails(self) -> None:
        """A folder prune could not remove is kept, with why, and fails the run (exit 1): under ``--json`` the document
        is the failure's too (``"ok": false``, ``error``, ``reason`` ``failed``), with what was removed beside it."""
        theirs = self.environment("theirs00", OTHER)
        gone = self.note("gone.stl", gone=True)
        remove = base._remove

        def refused(path: Path, what: str = base.WHAT) -> None:
            if Path(path) == theirs:
                raise base.Refused(f"cannot remove {what} at {path}: Permission denied", "denied")
            remove(path, what)

        with mock.patch.object(base, "_remove", refused):
            code, out, err = _run("prune", "--json")
            said = _run("prune")
        self.assertEqual((code, err), (1, ""))
        answer = json.loads(out)
        why = f"cannot remove an environment of cad {OTHER} at {theirs}: Permission denied"
        self.assertEqual((answer["ok"], answer["error"], answer["reason"]), (False, f"could not remove {theirs}",
                                                                              "failed"))
        self.assertEqual(answer["kept"], [{"path": str(theirs), "kind": "environments", "why": why}])
        self.assertEqual((answer["removed"]["environments"]["paths"], answer["removed"]["gone"]["paths"]),
                         ([], [str(gone)]))
        self.assertEqual(said, (1, f"kept {theirs}: {why}\nnothing removed\n", ""), "the text says the same")

    def test_the_server_s_tidying_removes_other_releases_environments_by_itself_as_prune_does(self) -> None:
        """Once for each server, as it starts (``Service.caught_up``), quietly: an environment of another release goes;
        one a process runs from stays, for the next start; this release's stay, whatever integrations they hold, and
        one with no release named. Where the update that started the server is still underway as it starts, nothing
        goes then: the tidying is done at the first tending after it has ended. Never on a timer after that, and
        never uv's cache, which only a person's ``cad cache prune`` touches."""
        import threading
        import types

        from cad._update import auto as auto_update
        from cad._viewer import service
        from cad._viewer.service import Service

        self.assertFalse(hasattr(service, "TIDY_SECONDS"), "no timer")
        mine, integrations = self.environment("mine0000", version()), self.environment("mine0001", version())
        theirs, held = self.environment("theirs00", OTHER), self.environment("theirs01", "0.11.8")
        unmarked = self.environment("unmarked", None)
        busy = {held}
        underway = [None]
        out, err = io.StringIO(), io.StringIO()

        def server():
            return types.SimpleNamespace(draining=False, stopping=threading.Event(), tidied=False,
                                         catching=types.SimpleNamespace(tend=lambda told: None))

        with mock.patch.object(auto_update, "tidy") as aside, mock.patch.object(auto_update, "report"), \
                mock.patch.object(auto_update, "tidy_cache", side_effect=AssertionError("never by the server")), \
                mock.patch.object(auto_update, "underway", side_effect=lambda: underway[0]), \
                mock.patch.object(releases, "running", side_effect=lambda path, **_: Path(path) in busy), \
                redirect_stdout(out), redirect_stderr(err):
            first = server()
            Service.caught_up(first, starting=True)
            self.assertFalse(theirs.exists(), "another release's environment, gone at the start")
            self.assertTrue(all(path.exists() for path in (mine, integrations, unmarked, held)))
            busy.clear()
            later = self.environment("theirs02", OTHER)
            for _tending in range(3):
                Service.caught_up(first)
            self.assertTrue(held.exists() and later.exists(), "nothing after the start, however long the server runs")
            self.assertEqual(aside.call_count, 1)
            # The next server: an update started it and is still underway as it starts.
            second = server()
            underway[0] = {"outcome": "underway"}
            Service.caught_up(second, starting=True)
            Service.caught_up(second)
            self.assertTrue(held.exists() and later.exists(), "nothing while the update is underway")
            underway[0] = None
            Service.caught_up(second)
            self.assertFalse(held.exists() or later.exists(), "at the first tending after it ended")
            self.assertEqual(aside.call_count, 2)
            Service.caught_up(second)
            self.assertEqual(aside.call_count, 2, "once for each server")
        self.assertTrue(all(path.exists() for path in (mine, integrations, unmarked)), "this release's stay")
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""), "quiet")

    def test_the_server_s_tidying_removes_the_release_folders_of_0_11_11_and_earlier_by_itself(self) -> None:
        """As ``cad cache prune`` removes them: the one ``installations/current`` names stays, and one a process runs
        from, which goes at a later tidying; the folder that held them goes with the last. Never by a server that
        itself runs from a release folder: the updater that brought it may yet go back to the release before."""
        old, current, held = self.release(OTHER), self.release("0.11.10"), self.release("0.11.8")
        installations.register("0.11.10", (str(releases.console(current)), str(base.interpreter(current)), str(current)))
        installations.point("0.11.10")
        kept = self.data()
        busy = {held}
        with mock.patch.object(releases, "running", side_effect=lambda path, **_: Path(path) in busy):
            with mock.patch.object(releases.sys, "prefix", str(current)):
                self.assertEqual(releases.tidy(), [], "a server that runs from a release folder removes none")
            self.assertEqual(releases.tidy(), [old])
            self.assertTrue(current.exists() and held.exists() and not old.exists())
            busy.clear()
            self.assertEqual(releases.tidy(), [held])
            self.assertEqual(releases.tidy(), [])
        self.assertTrue(current.exists(), "what the clients of 0.11.11 and earlier start")
        # The computer moves to the global cad: ``current`` names an environment that is no release folder.
        tool = self.root / "tools" / "cad"
        for path in (base.interpreter(tool), releases.console(tool)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        installations.register(version(), (str(releases.console(tool)), str(base.interpreter(tool)), str(tool)))
        installations.point(version())
        with mock.patch.object(releases, "running", return_value=False):
            self.assertEqual(releases.tidy(), [current])
        self.assertFalse(releases.root().exists(), "the folder that held them, empty now")
        self.assertTrue(all(path.exists() for path in kept), "data stays")
        with mock.patch.object(base, "_remove", side_effect=base.Refused("held")):
            self.release("0.11.9")
            self.assertEqual(releases.tidy(), [])
        with mock.patch.object(releases, "past", side_effect=OSError("unreadable")):
            self.assertEqual(releases.tidy(), [])

    def test_cad_s_own_entries_in_uv_s_cache_are_removed_where_a_person_asks(self) -> None:
        """Every update leaves the release before unpacked in uv's cache. ``uv cache clean cad``, uv's own command for
        one package, where ``cad cache prune`` is typed, and never by the server: only for a global install with a uv;
        never where cad's files are links into the cache; never forced: uv waits while another uv process is alive
        (measured: an app's ``uvx`` server line holds it for a whole session), and that is said; a uv that fails
        changes nothing."""
        import subprocess
        import types

        from cad._update import auto as auto_update

        tool = self.root / "tools" / "cad"
        site = tool / ("Lib/site-packages" if os.name == "nt" else "lib/python3.14/site-packages")
        (site / "cad").mkdir(parents=True)
        (site / "cad" / "__init__.py").write_text("", encoding="utf-8")
        ran: list = []
        outcome: list = [0]

        def run(command, **options):
            ran.append((command, options["timeout"]))
            if outcome[0] == "waits":
                raise subprocess.TimeoutExpired(command, options["timeout"])
            return types.SimpleNamespace(returncode=outcome[0])

        with mock.patch.object(auto_update, "global_install", return_value=auto_update.Global(tool, "/u/uv")), \
                mock.patch.object(base, "ensure", return_value=None), \
                mock.patch.object(auto_update.subprocess, "run", side_effect=run):
            self.assertEqual(auto_update.tidy_cache(), auto_update.CLEANED)
            self.assertEqual(ran, [(["/u/uv", "cache", "clean", "cad"], auto_update.CACHE_SECONDS)],
                             "uv's own command for one package, never forced")
            for failing, came in ((2, None), ("waits", auto_update.BUSY)):
                outcome[0] = failing
                self.assertEqual(auto_update.tidy_cache(), came)
            outcome[0] = 0
            with mock.patch.object(base, "ensure", side_effect=RuntimeError("no installation here")):
                self.assertEqual(auto_update.tidy_cache(), auto_update.CLEANED, "an environment that cannot be told")
            self.assertFalse(list(self.state.glob("uv-cache*")), "nothing is kept of it: it is done when asked")
            # cad's files are links into the cache (uv's link mode `symlink`): never.
            if os.name != "nt":
                real = self.root / "uv-cache" / "cad" / "__init__.py"
                real.parent.mkdir(parents=True)
                real.write_text("", encoding="utf-8")
                (site / "cad" / "__init__.py").unlink()
                (site / "cad" / "__init__.py").symlink_to(real)
                ran.clear()
                self.assertEqual(auto_update.tidy_cache(), auto_update.LINKED)
                self.assertEqual(ran, [], "uv is never asked")
        # No global install (pip, a checkout, a test), or no uv: nothing.
        with mock.patch.object(auto_update.subprocess, "run", side_effect=AssertionError("never run")):
            self.assertIsNone(auto_update.tidy_cache())
            with mock.patch.object(auto_update, "global_install", return_value=auto_update.Global(tool, None)):
                self.assertIsNone(auto_update.tidy_cache())
            with mock.patch.object(auto_update, "global_install", side_effect=OSError("unreadable")):
                self.assertIsNone(auto_update.tidy_cache(), "never raises")

    def test_prune_says_what_came_of_uv_s_cache(self) -> None:
        from cad._update import auto as auto_update

        for came, said in ((auto_update.CLEANED, "removed cad's releases from uv's cache (`uv cache clean cad`)\n"
                                                 "1 removed, 0 B freed\n"),
                           (auto_update.BUSY, "kept cad's releases in uv's cache: another uv process is running, and uv "
                                              "waits for it (run this again once it has ended, or `uv cache clean "
                                              "cad`)\nnothing removed\n"),
                           (auto_update.LINKED, "kept cad's releases in uv's cache: cad's files are links into it "
                                                "(uv's link mode symlink)\nnothing removed\n"),
                           (None, "nothing removed\n")):
            with self.subTest(came=came), mock.patch.object(auto_update, "tidy_cache", return_value=came) as asked:
                self.assertEqual(_run("prune"), (0, said, ""))
                asked.assert_called_once_with()

    def test_the_tidying_never_raises(self) -> None:
        self.environment("theirs00", OTHER)
        with mock.patch.object(base, "_remove", side_effect=base.Refused("held")):
            self.assertEqual(base.tidy(), [])
        with mock.patch.object(base, "others", side_effect=OSError("unreadable")):
            self.assertEqual(base.tidy(), [])

    def test_what_a_removal_frees_counts_no_file_another_link_keeps(self) -> None:
        env = self.environment("theirs00", OTHER, 8192)
        outside = self.root / "uv-cache" / "file"
        outside.parent.mkdir()
        outside.write_bytes(b"u" * 65536)
        try:
            os.link(outside, env / "linked")
        except OSError:
            self.skipTest("no hard links here")
        alone, both = cache.freed([env]), cache.freed([env, outside.parent])
        self.assertGreaterEqual(alone, 8192, "the environment's own files")
        self.assertLess(alone, 65536, "a file uv's cache links to frees nothing")
        self.assertGreaterEqual(both - alone, 65536, "every link to it removed: it is freed, once")


if __name__ == "__main__":
    unittest.main()
