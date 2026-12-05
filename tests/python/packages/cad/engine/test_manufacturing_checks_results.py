"""A manufacturing check's result (``cad dfm``, ``cad.<type>.dfm``) as its caller measures it (``api.check``): a
STEP's and an xbf's from its file, a model's from its ``.xbf``, by its document's reader's kernel process, else in a
process of its own (``manufacturing._watched``, ``checks.measure``). It equals the one the same document gets read from a file in this process, for every process,
with no process given and ranking candidates; the same check of the same bytes is the result kept on disk
(``checks.Disk``), measuring nothing, in a new process as in this one; an edit, other options or another file's bytes
-- even ones of the same size and time -- are measured again. In a state and a cache folder of this file's own."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import uuid
from pathlib import Path
from unittest import mock

from tests.python.support.manufacturing_fixtures import DECLARED, MEASURES, MODELS, SRC, _plain, _today

PROCESSES = ("cnc", "sheet", "molding", "printing")


class Fixture:
    """A script of ``text`` in a folder of its own, built in this process; its models' ``.xbf`` files, which their
    ids name here (``api.LOCATE``, as the ``cad`` command sets it), and how many checks were measured, not reused
    (``measured``: by the document's reader or by a process of the caller's own)."""

    def __init__(self, case: unittest.TestCase, text: str) -> None:
        from cad._internal import manufacturing
        from cad._engine import api

        self.case = case
        self.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="engine-dfm-")))
        case.addCleanup(shutil.rmtree, self.folder, True)
        self.script = self.folder / "parts.py"
        self.files: dict[str, str] = {}
        located = mock.patch.object(api, "LOCATE", self.files.get)
        located.start()
        case.addCleanup(located.stop)
        self.measured = 0
        watched = manufacturing._watched

        def counted(*args, **kwargs):
            self.measured += 1
            return watched(*args, **kwargs)

        counting = mock.patch.object(manufacturing, "_watched", counted)
        counting.start()
        case.addCleanup(counting.stop)
        by_reader = api._kernel_check

        def counted_by_reader(*args, **kwargs):
            found = by_reader(*args, **kwargs)
            self.measured += found is not None  # measured by the document's reader's kernel process
            return found

        reading = mock.patch.object(api, "_kernel_check", counted_by_reader)
        reading.start()
        case.addCleanup(reading.stop)
        self.ids = self.build(text)

    def build(self, text: str | None = None) -> list[str]:
        from cad._engine import build as engine_build
        from cad._engine.ids import file_id

        if text is not None:
            self.script.write_text(textwrap.dedent(text), encoding="utf-8")
        reports = engine_build.build(self.script, None, cwd=self.folder)
        self.case.assertTrue(all(report["ok"] for report in reports), reports)
        ids = []
        for report in reports:
            xbf = report["source"]["xbf"]
            ids.append(file_id(xbf))
            self.files[ids[-1]] = xbf
        return ids


def _restarted() -> None:
    """This process's store of kept results forgotten, as a new process starts with none: what it reads is on disk."""
    from cad._engine import checks

    checks._DISK.clear()


class SameResultTest(unittest.TestCase):
    """The caller's check of a document equals the check of it read from a file, process by process, and every
    finding's ref resolves in inspect."""

    def test_a_model_and_its_files_measure_as_they_read(self) -> None:
        import build123d as bd

        import cad
        from cad._engine import api

        fixture = Fixture(self, MODELS)
        for ident in fixture.ids:
            exported = fixture.folder / f"{ident}.xbf"
            api.export(ident, exported, progress=False)
            for process in PROCESSES:
                with self.subTest(model=ident, process=process):
                    held = cad.xbf.dfm(ident, process=process)
                    self.assertEqual(_plain(held), _plain(_today("xbf", exported, Path(ident), process)))
                    for finding in [f for f in held.findings if f.location and "/" in f.location][:2]:
                        self.assertIn(cad.xbf.inspect(ident, finding.location)["kind"], ("face", "edge"))
        plate = fixture.ids[0]
        exported = fixture.folder / f"{plate}.xbf"
        for process in ("molding", "printing"):
            with self.subTest(candidates=process):
                self.assertEqual(_plain(cad.xbf.dfm(plate, process=process, candidates=True)),
                                 _plain(_today("xbf", exported, Path(plate), process, candidates=True)))
        step = fixture.folder / "part.step"
        bd.export_step(bd.Box(30, 20, 6) - bd.Pos(5, 0, 0) * bd.Cylinder(2, 6), str(step))
        xbf = fixture.folder / f"{fixture.ids[1]}.xbf"
        # A file's reader is what differs from a model's, not its process (every process was compared above):
        # each file type by two processes, each process by one file. The .xbf a model is saved as is cad.xbf's,
        # checked as the file it is.
        for document_type, of, path, processes in (("step", cad.step, step, ("cnc", "molding")),
                                                   ("xbf", cad.xbf, xbf, ("sheet", "printing"))):
            for process in processes:
                with self.subTest(file=path.name, process=process):
                    held = of.dfm(path, process=process)
                    self.assertEqual(_plain(held), _plain(_today(document_type, path, path.resolve(), process)))
                    for finding in [f for f in held.findings if f.location and "face " in f.location][:1]:
                        self.assertEqual(of.inspect(path, finding.location)["kind"], "face")

    def test_a_declared_process_and_material_read_as_the_file_reads_them(self) -> None:
        """No process given: the part's declared process and material, read from the model's xbf as from a copy of
        it (``material_from_json`` against the XCAF label), in this process and, its kept results forgotten, from
        those on disk, alike."""
        import cad
        from cad._internal import manufacturing
        from cad._engine import api

        fixture = Fixture(self, DECLARED)
        (block,) = fixture.ids
        exported = fixture.folder / "exported.xbf"  # not block.xbf: the file its model writes
        api.export(block, exported, progress=False)
        self.assertEqual(api.check(block, {"type": "xbf", "process": None, "resolved": None, "candidates": False,
                                           "given": {}}, manufacturing._watched)["measured_in"], api.IN_CALLER)
        held = cad.xbf.dfm(block)
        today = _today("xbf", exported, Path(block), None)
        self.assertEqual(_plain(held), _plain(today))
        self.assertEqual(held.measurements["process"], "cnc")
        self.assertTrue({"process_declared", "material_declared"} <= {f.code for f in held.findings})
        self.assertEqual(_plain(cad.xbf.dfm(exported)), _plain(_today("xbf", exported, exported.resolve(), None)))
        _restarted()
        before = fixture.measured
        self.assertEqual(_plain(cad.xbf.dfm(block)), _plain(today))
        self.assertEqual(fixture.measured, before, "its result kept on disk: nothing measured")
        for process in ("cnc", "sheet"):
            with self.subTest(process=process):
                self.assertEqual(_plain(cad.xbf.dfm(block, process=process, material="steel")),
                                 _plain(_today("xbf", exported, Path(block), process, material="steel")))
        self.assertEqual(fixture.measured, before + 2)


class KeptResultTest(unittest.TestCase):
    """The same check of the same bytes is the result kept on disk: no process measures it."""

    def test_a_file_renamed_over_as_its_bytes_are_read_keys_the_check_by_them_once_the_rename_is_done(self) -> None:
        # Windows refuses an open of a file for the moment a build renames the new one over it: the check's key reads
        # the file once the rename is done, never answering that the document does not read.
        from cad._engine import atomic_replace, checks
        from tests.python.support.refusals import refused

        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "part.xbf"
            source.write_bytes(b"the part's bytes")
            whole = checks.digest(source)
            with mock.patch.object(atomic_replace, "WINDOWS", True), refused(source, 2) as tried:
                self.assertEqual(checks.digest(source), whole)
            self.assertEqual(tried, [3])

    def test_rewritten_printer_settings_change_the_check_key(self) -> None:
        from cad._internal import manufacturing
        from cad._engine import api, checks

        unmeasured = {"unmeasured": {"code": "c", "message": "m"}}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(api, "check", return_value=unmeasured) as check:
            printer = Path(folder) / "printer.json"
            source = Path(folder) / "part.xbf"
            source.touch()
            given = {"printer": str(printer)}
            for width in (200, 250):
                printer.write_text(json.dumps({"printable_area": ["0x0", f"{width}x200"], "printable_height": "200"}),
                                   encoding="utf-8")
                for process in (None, "printing"):
                    manufacturing.through_engine("xbf", source, process, given, False)
            before, explicit_before, after, explicit_after = (call.args[1] for call in check.call_args_list)
            self.assertNotEqual(checks.key(before, "test", None), checks.key(after, "test", None))
            self.assertNotEqual(checks.key(explicit_before, "test", None), checks.key(explicit_after, "test", None))
            printer.unlink()  # The measuring process does not need the caller's file.
            options = manufacturing.options("xbf", "printing", after["given"], printer_snapshot=after["printer_settings"])
            self.assertEqual(options["build_volume"], "250x200x200")

    def test_a_default_printer_is_read_by_the_caller_and_sent_in_the_check(self) -> None:
        from cad._internal import manufacturing
        from cad._engine import api, checks

        unmeasured = {"unmeasured": {"code": "c", "message": "m"}}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(api, "check", return_value=unmeasured) as check:
            printer = Path(folder) / "printer.json"
            source = Path(folder) / "part.xbf"
            source.touch()
            sent = []
            for width in (200, 250):
                printer.write_text(json.dumps({"printable_area": ["0x0", f"{width}x200"], "printable_height": "200"}),
                                   encoding="utf-8")
                with mock.patch.dict(os.environ, {"CAD_PRINTER": str(printer)}):
                    manufacturing.through_engine("xbf", source, None, {}, False)
                sent.append(check.call_args.args[1])
            self.assertEqual([call["printer_settings"]["volume_mm"] for call in sent], [[200, 200, 200], [250, 200, 200]])
            self.assertNotEqual(checks.key(sent[0], "test", None), checks.key(sent[1], "test", None))
            printer.unlink()  # The measuring process does not need the caller's file.
            snapshot = sent[1]["printer_settings"]
            self.assertEqual(manufacturing.options("xbf", "printing", {}, printer_snapshot=snapshot)["build_volume"],
                             "250x200x200")
            self.assertIsNone(manufacturing.options("xbf", "printing", {"technology": "sla"},
                                                    printer_snapshot=snapshot)["printer"])
            self.assertNotIn("printer", manufacturing.options("xbf", "cnc", {}, printer_snapshot=snapshot) or {})
            with mock.patch.dict(os.environ, {"CAD_PRINTER": ""}):
                manufacturing.through_engine("xbf", source, None, {}, False)
            self.assertNotIn("printer_settings", check.call_args.args[1])

    def test_a_declared_check_is_measured_against_the_printer_the_caller_sent(self) -> None:
        """The measuring process, which never reads ``CAD_PRINTER``, takes the printer the caller read from it and
        sent in the check (``printer_settings``)."""
        import build123d as bd

        from cad._engine import checks
        from cad._internal import dfm
        from cad.build123d import _dfm_check

        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "part.step"
            bd.export_step(bd.Box(10, 10, 10), str(source))
            snapshot = {"named_by": "CAD_PRINTER", "volume_mm": [250, 200, 200]}
            with mock.patch.object(_dfm_check, "_declared",
                                   side_effect=dfm.Unmeasured("stub", "measured elsewhere")) as declared:
                answer = checks.measure(source, {"type": "xbf", "process": None, "resolved": None,
                                                 "candidates": False, "given": {}, "printer_settings": snapshot})
        self.assertEqual(answer["unmeasured"], {"code": "stub", "message": "measured elsewhere"})
        self.assertEqual(declared.call_args.kwargs["printer_snapshot"], snapshot)

    def test_a_check_is_kept_by_its_document_version_and_its_options(self) -> None:
        import build123d as bd

        import cad

        fixture = Fixture(self, MODELS)
        plate = fixture.ids[0]
        first = cad.xbf.dfm(plate, process="cnc", material="aluminum")
        before = fixture.measured
        again = cad.xbf.dfm(plate, process="cnc", material="aluminum")
        self.assertEqual(_plain(again), _plain(first))
        self.assertEqual(fixture.measured, before, "kept: nothing measured")

        cad.xbf.dfm(plate, process="cnc", material="steel")  # other options: measured
        self.assertEqual(fixture.measured, before + 1)

        fixture.build()  # the same code run again: the same bytes, kept
        cad.xbf.dfm(plate, process="cnc", material="aluminum")
        self.assertEqual(fixture.measured, before + 1)

        fixture.build(MODELS.replace("bd.Box(40, 30, 10)", "bd.Box(44, 30, 10)"))  # an edit: a new version
        edited = cad.xbf.dfm(plate, process="cnc", material="aluminum")
        self.assertEqual(fixture.measured, before + 2)
        self.assertNotEqual(edited.measurements["bodies"][0]["bbox_mm"], first.measurements["bodies"][0]["bbox_mm"])

        # Two boxes' STEPs of one size (spaces after the end), the second written over the first at its time:
        # its digest, not its stat, says it changed.
        step, other = fixture.folder / "part.step", fixture.folder / "other.step"
        bd.export_step(bd.Box(30, 20, 6), str(step))
        bd.export_step(bd.Box(30, 20, 9), str(other))
        thin, thick = step.read_bytes(), other.read_bytes()
        width = max(len(thin), len(thick)) + 8
        step.write_bytes(thin + b" " * (width - len(thin)))
        cad.step.dfm(step, process="printing")
        cad.step.dfm(step, process="printing")
        self.assertEqual(fixture.measured, before + 3, "an unchanged file is not read again")
        stat = step.stat()
        step.write_bytes(thick + b" " * (width - len(thick)))
        os.utime(step, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual((step.stat().st_size, step.stat().st_mtime_ns), (stat.st_size, stat.st_mtime_ns))
        changed = cad.step.dfm(step, process="printing")
        self.assertEqual(fixture.measured, before + 4)
        self.assertAlmostEqual(changed.measurements["bodies"][0]["volume_mm3"], 5400.0, delta=1e-6)

    def test_other_options_and_other_bytes_measure_again_and_only_a_clean_result_is_kept(self) -> None:
        import build123d as bd

        import cad
        from cad._engine.checks import clean

        fixture = Fixture(self, MODELS)
        step = fixture.folder / "part.step"
        bd.export_step(bd.Box(30, 20, 6), str(step))
        before = fixture.measured
        for technology in ("fdm", "sls", "sla"):
            cad.step.dfm(step, process="printing", technology=technology)
        self.assertEqual(fixture.measured, before + 3, "other options measure again")
        bd.export_step(bd.Box(30, 20, 9), str(step))
        cad.step.dfm(step, process="printing", technology="fdm")
        self.assertEqual(fixture.measured, before + 4, "other bytes measure again")
        self.assertTrue(clean({"measured": {"report": {"partial": False}}}))
        for unkept in ({"unmeasured": {"code": "c", "message": "m"}}, {"refused": "no"},
                       {"measured": {"report": {"partial": True}}},
                       {"measured": {"report": {"partial_sections": ["holes"]}}}):
            self.assertFalse(clean(unkept), unkept)

    def test_a_kept_result_outlives_the_process(self) -> None:
        """Kept on disk in the cache folder: a new process's same check of the same file, or of the same model's
        unchanged xbf, measures nothing; another file's bytes, an edited model or an entry that does not read measure
        again."""
        import build123d as bd

        import cad

        fixture = Fixture(self, MODELS)
        plate = fixture.ids[0]
        step = fixture.folder / "kept.step"
        bd.export_step(bd.Box(30, 20, 6), str(step))
        first = cad.step.dfm(step, process="printing")
        model = cad.xbf.dfm(plate, process="cnc", tools="11")
        _restarted()
        before = fixture.measured
        fixture.build()
        self.assertEqual(_plain(cad.step.dfm(step, process="printing")), _plain(first))
        self.assertEqual(_plain(cad.xbf.dfm(plate, process="cnc", tools="11")), _plain(model))
        self.assertEqual(fixture.measured, before, "the new process measured none")

        kept = list((Path(os.environ["CAD_CACHE_DIR"]) / "documents" / plate / "checks").glob("*.json"))
        self.assertEqual(len(kept), 1)
        kept[0].write_bytes(b"{not json")
        _restarted()
        self.assertEqual(_plain(cad.xbf.dfm(plate, process="cnc", tools="11")), _plain(model))
        self.assertEqual(fixture.measured, before + 1, "an entry that does not read is measured again")
        self.assertEqual(json.loads(kept[0].read_text(encoding="utf-8"))["result"]["measured"]["process"], "cnc")

        bd.export_step(bd.Box(30, 20, 9), str(step))
        fixture.build(MODELS.replace("bd.Box(40, 30, 10)", "bd.Box(46, 30, 10)"))
        _restarted()
        cad.step.dfm(step, process="printing")
        cad.xbf.dfm(plate, process="cnc", tools="11")
        self.assertEqual(fixture.measured, before + 3, "other bytes, another build")

    def test_the_disk_store_holds_one_version_and_its_bounds_and_drops_what_does_not_read(self) -> None:
        from cad._engine.checks import Disk
        from cad._state.folder import Folder

        folder = Folder(tempfile.mkdtemp(prefix="engine-dfm-disk-"))
        self.addCleanup(shutil.rmtree, folder.root, True)
        a, b, c = (str(uuid.uuid4()) for _ in range(3))  # ids, as the cache folder's are named
        store = Disk(lambda: folder, limit=2)
        store.keep(a, "r1", "cnc", {"x": 1}, MEASURES)
        store.keep(a, "r1", "sheet", {"x": 2})
        self.assertEqual((store.get(a, "r1", "cnc"), store.get(a, "r2", "cnc")), (({"x": 1}, MEASURES), None),
                         "kept with what measured it")
        store.keep(a, "r2", "cnc", {"x": 3})
        self.assertEqual(len(folder.names(f"documents/{a}/checks")), 1, "another version's results went")
        store.keep(b, "r", "cnc", {"x": 4})
        store.keep(c, "r", "cnc", {"x": 5})
        self.assertEqual((store.status()["held"], store.get(a, "r2", "cnc")), (2, None), "the least recently used went")
        self.assertEqual(folder.names(f"documents/{a}"), [], "its checks/ folder, empty, went with its last result")
        (place,) = folder.names(f"documents/{c}/checks")
        folder.write(f"documents/{c}/checks/{place}", json.dumps({"format": 1, "version": "other", "check": "cnc",
                                                                   "result": {}, "by": {}}).encode())
        self.assertIsNone(store.get(c, "r", "cnc"))
        self.assertEqual(folder.names(f"documents/{c}"), [], "never served, and removed")
        self.assertIsNone(Disk(lambda: None).get(a, "r", "cnc"), "no cache folder: nothing on disk")

    def test_a_wiped_or_sealed_cache_folder_keeps_nothing_and_says_nothing(self) -> None:
        """The half-written files a stopped engine left are swept as the folder is listed; a result gone since (its
        folder wiped) leaves the index as it is asked for; and a folder that takes no write keeps nothing, with
        nothing remembered of it."""
        from cad._engine.checks import Disk
        from cad._state.folder import Folder

        root = Path(tempfile.mkdtemp(prefix="engine-dfm-wiped-"))
        self.addCleanup(shutil.rmtree, root, True)
        cache = Folder(root / "cache")
        store = Disk(lambda: cache)
        a, b = str(uuid.uuid4()), str(uuid.uuid4())
        store.keep(a, "r", "cnc", {"x": 1})
        store.keep(b, "d", "cnc", {"x": 2})
        self.assertEqual(store.status()["held"], 2)

        shutil.rmtree(cache.path("documents"))  # a person wiping the cache folder
        self.assertIsNone(store.get(a, "r", "cnc"))
        self.assertIsNone(store.get(b, "d", "cnc"))
        self.assertEqual(store.status()["held"], 0, "gone with its folder: out of the index as it is asked for")

        sealed = {"on": True}

        class Sealed(Folder):
            def write(self, inside: str, data: bytes, mode: int | None = None) -> Path:
                if sealed["on"]:
                    raise PermissionError(inside)
                return super().write(inside, data, mode)

        folder = Sealed(root / "sealed")
        folder.path(f"documents/{a}/checks").mkdir(parents=True)
        folder.path(f"documents/{a}/checks/0-0.json.1.ab.tmp").write_bytes(b"{")
        disk = Disk(lambda: folder)
        disk.keep(a, "r", "cnc", {"x": 1})
        self.assertEqual((disk.get(a, "r", "cnc"), disk.status()["held"]), (None, 0), "no write taken: nothing kept")
        self.assertEqual(folder.names(f"documents/{a}/checks"), [], "the half-written file swept as it was listed")
        sealed["on"] = False
        disk.keep(a, "r", "cnc", {"x": 1})
        self.assertEqual(disk.get(a, "r", "cnc"), ({"x": 1}, {}), "kept as soon as it takes one")

    def test_the_code_is_in_the_key_and_what_measured_it_is_kept_with_it(self) -> None:
        """A result is kept under its check, its release and its library's code -- another code is another
        check -- with what measured it beside it, served to a caller its measurer measures for: never one of
        another library's version, always one with no kernel, which names no library."""
        from cad._engine.checks import Disk, key
        from cad._engine.contract import measures_for
        from cad._state.folder import Folder

        other = {**MEASURES, "code": "other"}
        newer = {**MEASURES, "libraries": {**MEASURES["libraries"], "build123d": "0.13.1"}}
        bare = {**MEASURES, "libraries": {}}
        keys = {key({"type": "step", "token": "t"}, "1.0.0", measures["code"])
                for measures in (MEASURES, other, newer, bare)}
        self.assertEqual(len(keys), 2, "the code alone of what measures it")
        self.assertEqual(key({"type": "step", "token": "a", "measures": other}, "1.0.0", "c0de"),
                         key({"type": "step", "token": "b"}, "1.0.0", "c0de"), "never its token or own")
        self.assertTrue(measures_for(MEASURES, MEASURES) and measures_for(bare, MEASURES))
        self.assertFalse(measures_for(other, MEASURES) or measures_for(newer, MEASURES) or measures_for(None, MEASURES))
        root = Path(tempfile.mkdtemp(prefix="engine-dfm-by-"))
        self.addCleanup(shutil.rmtree, root, True)
        folder = Folder(root)
        store = Disk(lambda: folder)
        ident = str(uuid.uuid4())
        store.keep(ident, "v1", "k", {"x": 1}, MEASURES)
        result, by = store.get(ident, "v1", "k")
        self.assertEqual((result, measures_for(bare, by), measures_for(newer, by)), ({"x": 1}, True, False))

    def test_what_measures_is_the_code_as_it_loaded_and_the_b_rep_checks_libraries(self) -> None:
        """Taken when a check is first asked, never as ``cad._engine`` is imported, of every source file -- a
        ``.py``, or the ``.pyc`` an install of bytecode alone has in its place, never ``__pycache__`` -- read again
        only once one's size or time changes; a code edited since the library loaded is no other process's. The
        libraries a B-rep check measures with, each read from the path's listings (two of one name in a folder:
        the one written last); a process with no kernel names no library."""
        import importlib.metadata
        import importlib.util

        import cad
        from cad._engine import _measuring, contract

        imported = subprocess.run([sys.executable, "-c", "import sys, cad._engine; print('cad._engine._measuring' in "
                                   "sys.modules)"], env={**os.environ, "PYTHONPATH": str(SRC)}, capture_output=True,
                                  text=True, check=True)
        self.assertEqual(imported.stdout.strip(), "False", "nothing of it loads, nor is taken, on import")
        self.assertFalse(contract.measuring()["code"].endswith(_measuring.EDITED), "the code as this process loaded it")
        with mock.patch.dict(_measuring._TAKEN, clear=True), mock.patch.object(cad, "_LOADED_NS", 0):
            self.assertTrue(contract.measuring()["code"].endswith(_measuring.EDITED), "edited since it loaded")
        self.assertEqual(set(contract.measure()["libraries"]), {"build123d", "OCP", "bd_materials", "numpy", "shapely"})
        self.assertEqual(contract.measure()["libraries"]["shapely"], importlib.metadata.version("shapely"))
        with mock.patch.object(importlib.metadata, "version", side_effect=AssertionError("the long way")):
            self.assertEqual(_measuring._version("OCP", _measuring.MEASURING["OCP"], {"cadquery_ocp": "8.0.1"}),
                             "8.0.1", "cadquery-ocp as well as its -novtk, from the listings")
            self.assertIsNone(_measuring._version("bd_materials_not_here", ("bd-materials-not-here",), {}),
                              "a library not installed: None, never asked the long way")
        site = Path(tempfile.mkdtemp(prefix="engine-dfm-site-"))
        self.addCleanup(shutil.rmtree, site, True)
        for said, when in (("1.1", 2_000_000_000), ("1.0", 1_000_000_000)):
            (site / f"twice-{said}.dist-info").mkdir()
            (site / f"twice-{said}.dist-info" / "METADATA").write_text("Name: twice\n", encoding="utf-8")
            os.utime(site / f"twice-{said}.dist-info" / "METADATA", ns=(when, when))
        with mock.patch.object(sys, "path", [str(site)]):
            self.assertEqual(_measuring._installed(), {"twice": "1.1"}, "the one written last")
        with mock.patch.object(importlib.util, "find_spec", return_value=None):
            self.assertEqual(contract.measure()["libraries"], {}, "no kernel: no library named")
        root = Path(tempfile.mkdtemp(prefix="engine-dfm-code-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "__pycache__").mkdir()
        for name, data in (("a.py", b"a"), ("b.pyc", b"b"), ("a.pyc", b"x"), ("__pycache__/a.cpython.pyc", b"y")):
            (root / name).write_bytes(data)
        first = contract.measure(root)["code"]
        with mock.patch("builtins.open", side_effect=AssertionError("read again")):
            self.assertEqual(_measuring._code(root)[0], first, "the same files, sizes and times: none read")
        for name, changes in (("a.pyc", False), ("__pycache__/a.cpython.pyc", False), ("b.pyc", True), ("a.py", True)):
            with self.subTest(name=name):
                (root / name).write_bytes(b"edited " + name.encode())
                self.assertEqual(contract.measure(root)["code"] != first, changes)
                first = contract.measure(root)["code"]


if __name__ == "__main__":
    unittest.main()
