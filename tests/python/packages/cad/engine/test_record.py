"""The record (``cad._engine.record``): its atomic files, liveness by a held lock and the sweep of the dead, the
count rule's admission (in one process, and two processes admitting at once) and its room, taken where nothing
need make way, leases by their age, and the id -> path list. Every record is a temporary
folder of the test's own (``CAD_RUNTIME_DIR``, its state and cache folders beside it)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cad._state import places
from cad._engine import record
from cad._engine.record import Entry


class RecordCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="record-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        patched = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.root),
                                               "CAD_STATE_DIR": str(self.root / "state"),
                                               "CAD_CACHE_DIR": str(self.root / "cache")})
        patched.start()
        self.addCleanup(patched.stop)

    def worker(self, key: str, state: str = "idle", last_used: float = 0.0, rss: float = 0.0) -> record.Held:
        """A live worker of this process's: its entry claimed, its record and state written."""
        held = record.claim(key)
        assert held is not None
        self.addCleanup(held.handle.close)
        held.write(record.RECORD, {"format": "cad worker/1", "key": key, "pid": os.getpid()})
        held.write(record.STATE, {"state": state, "lastUsed": last_used, "rssMb": rss})
        return held


class Files(RecordCase):
    def test_a_json_file_is_written_whole_and_read_back_and_a_bad_or_missing_one_is_unknown(self) -> None:
        path = self.root / "state.json"
        record.write_json(path, {"state": "idle", "rssMb": 12.5})
        self.assertEqual(record.read_json(path), {"state": "idle", "rssMb": 12.5})
        self.assertEqual(sorted(each.name for each in self.root.iterdir()), ["state.json"], "nothing staged is left")
        for text in ("{\"state\": ", "[1, 2]", ""):
            path.write_text(text, encoding="utf-8")
            self.assertIsNone(record.read_json(path), text)
        self.assertIsNone(record.read_json(self.root / "missing.json"))

    def test_a_record_file_of_any_bytes_is_read_as_unknown_never_an_error(self) -> None:
        path = self.root / "state.json"
        for data in (bytes(range(256)) * 4, b'{"state": "\xff"}', b"\xef\xbb\xbf{}", b"[" * 100_000, b"\x00"):
            path.write_bytes(data)
            self.assertIsNone(record.read_json(path), data[:20])
        path.unlink()
        path.mkdir()
        self.assertIsNone(record.read_json(path), "a folder in its place")
        with open(self.root / record.IDS, "wb") as file:
            file.write(b'{"id": "abc", "path": "/models/arm.xbf"}\n' + bytes(range(128, 256)) + b"\n" + b"[" * 100_000
                       + b"\n")
        self.assertEqual(record.ids_lookup("abc"), "/models/arm.xbf", "each line that is no id's skipped")

    def test_a_write_that_fails_leaves_the_file_as_it_was_and_nothing_beside_it(self) -> None:
        path = self.root / "record.json"
        record.write_json(path, {"pid": 1})
        with self.assertRaises(TypeError):
            record.write_json(path, {"pid": object()})
        self.assertEqual(record.read_json(path), {"pid": 1})
        self.assertEqual([each.name for each in self.root.iterdir()], ["record.json"])

    def test_the_workers_are_in_the_record_and_a_key_is_one_folder_s_name(self) -> None:
        self.assertEqual(places.workers_dir(), self.root.resolve() / "workers")
        for bad in ("..", "../escape", "a/b", "", ".hidden"):
            with self.assertRaises(ValueError):
                record.entry(bad)


class Liveness(RecordCase):
    def test_a_held_entry_lives_and_a_second_claim_of_it_is_refused_and_a_let_go_leaves_nothing(self) -> None:
        held = self.worker("a" * 16)
        self.assertIsNone(record.claim("a" * 16))
        self.assertEqual(record.sweep(), [])
        self.assertEqual([each.key for each in record.entries()], ["a" * 16])
        held.let_go()
        self.assertEqual(record.entries(), [])

    def test_a_claim_waits_for_a_holder_on_its_way_out_and_takes_the_entry_as_it_goes(self) -> None:
        held = self.worker("d" * 16, state="retiring")
        taken: list[record.Held | None] = []
        claiming = threading.Thread(target=lambda: taken.append(record.claim("d" * 16)))
        claiming.start()
        time.sleep(0.2)
        self.assertTrue(claiming.is_alive(), "waited for: its holder is retiring")
        held.let_go()
        claiming.join(10)
        self.assertIsNotNone(taken[0], "taken as the holder went")
        self.addCleanup(taken[0].handle.close)
        self.assertIsNone(record.entry("d" * 16).state(), "the one that went left nothing of its own")
        # One that never goes is waited for no longer than a caller waits for a start.
        with mock.patch.object(record, "LEAVING_SECONDS", 0.1):
            taken[0].write(record.STATE, {"state": "retiring"})
            self.assertIsNone(record.claim("d" * 16))

    @unittest.skipIf(os.name == "nt", "Windows removes no open file: a live member's folder is not removed under it")
    def test_a_member_whose_folder_was_made_again_by_the_next_of_its_key_touches_none_of_it_and_goes(self) -> None:
        # Its folder removed while it lives (a sweep of the temporary folder) and made again by the next worker of its
        # script: that folder is the next one's, which the first neither writes nor removes, and its idle look has it go.
        from types import SimpleNamespace

        from cad._engine.worker import goes

        first = self.worker("e" * 16)
        folder = first.entry.folder
        shutil.rmtree(folder)
        second = self.worker("e" * 16, state="busy", rss=12.0)
        first.write(record.STATE, {"state": "retiring"})
        self.assertEqual(record.read_json(folder / record.STATE)["state"], "busy", "the next one's state, as it wrote it")
        state = {"state": "idle", "lastUsed": time.time(), "rssMb": None}
        member = SimpleNamespace(folder=folder, held=first, key="e" * 16, lock=threading.Lock(),
                                 retiring=threading.Event(), idle=3600.0, busy=False, taking=False, ceiling=None,
                                 state=state, set=state.update, snapshot=lambda: dict(state))
        self.assertTrue(goes(member), "nobody can see it: it goes")
        first.let_go()
        self.assertEqual([each.key for each in record.entries()], ["e" * 16], "the next one's folder stays")
        self.assertTrue(second.ours())
        self.assertEqual(record.read_json(folder / record.STATE)["rssMb"], 12.0)
        second.let_go()
        self.assertEqual(record.entries(), [])

    def test_an_entry_whose_lock_is_free_is_dead_and_swept_its_crash_log_kept_a_day(self) -> None:
        held = self.worker("b" * 16)
        (held.entry.folder / record.STDERR).write_text("Traceback: the kernel died\n", encoding="utf-8")
        held.handle.close()  # killed: nothing let it go
        self.assertEqual(record.sweep(), ["b" * 16])
        self.assertEqual(record.entries(), [])
        log = places.workers_dir() / f"{'b' * 16}.crash.log"
        self.assertEqual(log.read_text(encoding="utf-8"), "Traceback: the kernel died\n")
        self.assertEqual(record.sweep(now=time.time() + record.CRASH_LOG_SECONDS - 60), [])
        self.assertTrue(log.exists(), "kept for a day")
        record.sweep(now=time.time() + record.CRASH_LOG_SECONDS + 60)
        self.assertFalse(log.exists())

    def test_an_admitted_entry_counts_as_starting_until_it_is_too_old_to_be(self) -> None:
        self.assertEqual(record.admit("c" * 16, cap=4), record.Admit(None))
        self.assertEqual(record.sweep(), [], "starting: its process has not taken its lock yet")
        self.assertEqual(record.sweep(now=time.time() + record.STARTING_SECONDS + 1), ["c" * 16])
        again = record.claim("c" * 16)
        self.assertIsNotNone(again, "a later claim makes it again")
        self.addCleanup(again.handle.close)

    def test_a_dead_entry_s_folder_that_a_held_file_keeps_is_swept_again_at_once_never_starting(self) -> None:
        # On Windows nothing renames or removes a file a process holds open: the log a killed worker's child still
        # writes to keeps its folder once the sweep has removed the rest, and the folder's own time has just moved.
        held = self.worker("f" * 16)
        (held.entry.folder / record.STDERR).write_text("Traceback: killed\n", encoding="utf-8")
        held.handle.close()  # killed: nothing let it go

        def refused(*_args, **_kwargs) -> None:
            raise PermissionError("the file is held open by another process")

        def held_open(path, ignore_errors: bool = False) -> None:
            for each in Path(path).iterdir():
                if each.name != record.STDERR:
                    each.unlink()

        with mock.patch.object(record, "replace_atomic", refused), \
                mock.patch.object(record.shutil, "rmtree", held_open):
            self.assertEqual(record.sweep(), ["f" * 16])
        self.assertEqual([each.key for each in record.entries()], ["f" * 16], "the file held keeps its folder")
        self.assertEqual(record.sweep(), ["f" * 16], "dead, and let go now: removed at once")
        self.assertEqual(record.entries(), [])
        log = places.workers_dir() / f"{'f' * 16}.crash.log"
        self.assertEqual(log.read_text(encoding="utf-8"), "Traceback: killed\n", "what it said is kept all the same")


# A process that takes the record's lock as every cad process does for a moment, and is stopped there (a Ctrl-Z, a
# debugger): here it holds it until its input ends.
HOLDER = """\
import sys
from cad._engine import record
with record._registry():
    print("holding", flush=True)
    sys.stdin.read()
"""


class Locks(RecordCase):
    """The record's lock, which every holder holds for a moment: waited for ``LOCK_SECONDS`` at most, once while another
    process holds it longer, which is then named; a change fails, a look is made without it, never taken for none."""

    def holder(self) -> subprocess.Popen:
        """A process holding the record's lock until its input is closed."""
        child = subprocess.Popen([sys.executable, "-c", HOLDER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 env=os.environ.copy(), text=True)

        def let_go() -> None:
            child.stdin.close()
            child.wait(60)
            child.stdout.close()

        self.addCleanup(let_go)
        self.assertEqual(child.stdout.readline(), "holding\n")
        return child

    def test_a_lock_held_past_its_bound_names_its_holder_is_waited_for_once_and_a_look_does_without_it(self) -> None:
        held = self.worker("a" * 16)
        child = self.holder()
        waits: list[float] = []
        real = record.exclusive

        def exclusive(path, **how):
            waits.append(how["seconds"])
            return real(path, **how)

        with mock.patch.object(record, "LOCK_SECONDS", 0.5), mock.patch.object(record, "exclusive", exclusive):
            with self.assertRaises(record.Locked) as said:
                record.sweep()
            self.assertEqual(said.exception.holder, child.pid)
            self.assertIn(f"{record.REGISTRY_LOCK} is held by process {child.pid}, which has not let it go in 0.5 s",
                          str(said.exception))
            self.assertIn(f"continue process {child.pid} or end it", str(said.exception))
            self.assertEqual(record.refusal(), str(said.exception))
            with self.assertRaises(record.Locked):
                record.admit("b" * 16)
            self.assertEqual([each.entry.key for each in record.alive()], ["a" * 16], "read without it, never none")
            self.assertTrue(record.lives(held.entry))
            self.assertEqual(waits, [0.5, 0.0, 0.0, 0.0, 0.0], "waited for once; after that, looked at")
            child.stdin.close()
            child.wait(60)
            self.assertEqual(record.sweep(), [], "had again as it is let go")
            self.assertIsNone(record.refusal())
            self.assertEqual(waits[-1], 0.5, "and waited for whole again")
        self.assertEqual(record.alive()[0].entry.key, "a" * 16)

    def test_a_lock_file_that_cannot_be_opened_is_said_and_the_record_is_read_and_let_go_without_it(self) -> None:
        held = self.worker("c" * 16)
        lock = places.engine_dir() / record.REGISTRY_LOCK
        lock.unlink()
        lock.mkdir()  # a folder where the lock's file would be
        with self.assertRaises(record.Locked) as said:
            record.sweep()
        self.assertIsNone(said.exception.holder)
        self.assertIn(f"{record.REGISTRY_LOCK} cannot be opened (", str(said.exception))
        self.assertIn("remove it, and cad makes it again", str(said.exception))
        self.assertEqual(record.refusal(), str(said.exception))
        self.assertEqual([each.entry.key for each in record.alive()], ["c" * 16], "read without it, never none")
        self.assertTrue(record.lives(held.entry))
        held.let_go()
        self.assertFalse(record.lives(held.entry), "its lock let go")
        self.assertTrue(held.entry.folder.is_dir(), "its folder a dead entry's, for the next sweep")
        lock.rmdir()
        self.assertEqual(record.sweep(), ["c" * 16])
        self.assertIsNone(record.refusal())

    def test_the_holder_of_the_record_s_lock_is_named_in_its_file_while_it_holds_it_alone(self) -> None:
        from cad._engine import workers

        lock = places.engine_dir() / record.REGISTRY_LOCK

        def kept() -> bytes:
            # Read as another process reads it: past the one byte the lock covers, which on Windows no handle but the
            # holder's may read while it is held.
            with open(lock, "rb") as handle:
                handle.seek(1)
                return handle.read()

        with record._registry():
            said = json.loads(kept())
        self.assertEqual(said, workers.own())
        self.assertEqual(kept(), b"", "let go: it names none")


class Count(RecordCase):
    def test_below_the_cap_a_worker_is_admitted_and_nothing_retires(self) -> None:
        self.worker("1" * 16)
        self.assertEqual(record.admit("2" * 16, cap=2), record.Admit(None))
        self.assertTrue((places.workers_dir() / ("2" * 16)).is_dir(),
                        "its folder is made: the next admission counts it")

    def test_at_the_cap_the_least_recently_used_idle_unwatched_worker_retires(self) -> None:
        self.worker("1" * 16, last_used=300)
        oldest = self.worker("2" * 16, last_used=100)
        watched = self.worker("3" * 16, last_used=50)
        record.Lease(watched.entry.folder, "viewer").renew()
        self.worker("4" * 16, state="building", last_used=10)
        admitted = record.admit("5" * 16, cap=4)
        self.assertEqual(admitted, record.Admit(oldest.entry))
        self.assertTrue((oldest.entry.folder / record.RETIRING).exists())
        # The next admission counts the one retiring as gone, and the one admitted as starting.
        self.assertEqual(record.admit("6" * 16, cap=4).retire, self.worker_entry("1" * 16))

    def worker_entry(self, key: str) -> Entry:
        return record.entry(key)

    def test_at_the_cap_with_every_worker_busy_or_watched_the_cap_is_exceeded(self) -> None:
        watched = self.worker("1" * 16, last_used=1)
        record.Lease(watched.entry.folder, "page-1").renew()
        self.worker("2" * 16, state="previewing")
        self.assertEqual(record.admit("3" * 16, cap=2), record.Admit(None, over=True))
        self.assertFalse(any((each.folder / record.RETIRING).exists() for each in record.entries()))

    def test_over_the_cap_the_count_is_given_back_once_workers_are_idle_least_recently_used_first(self) -> None:
        busy = self.worker("1" * 16, state="building", last_used=1)
        newest = self.worker("2" * 16, last_used=300)
        oldest = self.worker("3" * 16, last_used=100)
        watched = self.worker("4" * 16, last_used=50)
        record.Lease(watched.entry.folder, "viewer").renew()
        self.assertEqual(record.trim(cap=4), [], "at the cap: nothing")
        self.assertEqual(record.trim(cap=3), [oldest.entry], "one over: the least recently used idle one")
        self.assertEqual(record.trim(cap=3), [], "the one retiring counts as gone: back at the cap")
        self.assertEqual(record.trim(cap=1), [newest.entry], "over by two, one idle and unwatched left: that one")
        self.assertEqual({each.key for each in record.entries() if (each.folder / record.RETIRING).exists()},
                         {oldest.entry.key, newest.entry.key})
        self.assertEqual(record.trim(cap=1), [], "the busy one and the watched one stand over the cap")
        self.assertFalse((busy.entry.folder / record.RETIRING).exists())
        self.assertFalse((watched.entry.folder / record.RETIRING).exists())

    def reader(self, key: str, last_used: float = 0.0) -> record.Held:
        """A live, idle reader of this process's: its entry claimed, its state written."""
        held = record.claim(key, record.READERS)
        assert held is not None
        self.addCleanup(held.handle.close)
        held.write(record.STATE, {"state": "idle", "lastUsed": last_used})
        return held

    def test_room_below_the_cap_makes_the_folder_and_at_the_cap_retires_none_and_changes_nothing(self) -> None:
        self.reader("1" * 16, last_used=1)
        self.assertTrue(record.room("2" * 16, cap=2))
        self.assertTrue((places.readers_dir() / ("2" * 16)).is_dir(), "its folder is made: it counts as starting")
        self.assertFalse(record.room("2" * 16, cap=8), "one of its key is starting")
        self.assertFalse(record.room("3" * 16, cap=2), "the one alive and the one starting fill the cap")
        self.assertFalse((places.readers_dir() / ("3" * 16)).exists())
        self.assertFalse(any((each.folder / record.RETIRING).exists() for each in record.entries(record.READERS)),
                         "no idle reader is asked to make way")
        admitted = record.admit("3" * 16, cap=2, kind=record.READERS)
        self.assertEqual(admitted.retire, record.entry("1" * 16, record.READERS), "where an admission retires the idle one")

    def test_the_cap_is_the_variable_else_the_cores(self) -> None:
        with mock.patch.dict(os.environ, {"CAD_WORKERS": "3"}):
            self.assertEqual(record.worker_cap(), 3)
        for unset in ("", "none", "0", "-2"):
            with mock.patch.dict(os.environ, {"CAD_WORKERS": unset}):
                self.assertEqual(record.worker_cap(), os.cpu_count() or 1)

    def test_two_processes_admitting_at_once_retire_one_worker_and_count_each_other(self) -> None:
        held = self.worker("0" * 16, last_used=1)
        code = ("import json, sys\n"
                "from cad._engine import record\n"
                "sys.stdout.write('ready\\n'); sys.stdout.flush()\n"
                "sys.stdin.readline()\n"
                "admitted = record.admit(sys.argv[1], cap=1)\n"
                "print(json.dumps([admitted.retire.key if admitted.retire else None, admitted.over]))\n")
        children = []
        for key in ("a" * 16, "b" * 16):
            child = subprocess.Popen([sys.executable, "-c", code, key], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     env=os.environ.copy(), text=True)
            self.addCleanup(child.kill)
            children.append(child)
        for child in children:
            self.assertEqual(child.stdout.readline(), "ready\n")
        for child in children:  # both go at once
            child.stdin.write("go\n")
            child.stdin.flush()
        said = sorted((json.loads(child.communicate(timeout=60)[0]) for child in children), key=json.dumps)
        self.assertEqual(said, [["0" * 16, False], [None, True]],
                         "one retires the idle worker; the other counts the first as starting and exceeds the cap")
        self.assertTrue((held.entry.folder / record.RETIRING).exists())
        self.assertEqual({each.key for each in record.entries()}, {"0" * 16, "a" * 16, "b" * 16})


class Leases(RecordCase):
    def test_a_lease_watches_while_it_is_younger_than_its_age_and_not_once_dropped(self) -> None:
        held = self.worker("d" * 16)
        lease = record.Lease(held.entry.folder, "mcp-1234")
        self.assertFalse(held.entry.watched())
        lease.renew()
        self.assertTrue(held.entry.watched())
        stale = time.time() - record.LEASE_SECONDS - 1
        os.utime(lease.path, (stale, stale))
        self.assertFalse(held.entry.watched(), "a holder that stopped renewing")
        self.assertTrue(held.entry.watched(now=stale + 1))
        lease.renew()
        self.assertTrue(held.entry.watched())
        lease.drop()
        lease.drop()
        self.assertFalse(held.entry.watched())
        with self.assertRaises(ValueError):
            record.Lease(held.entry.folder, "../x")

    def test_a_lease_dropped_as_the_folder_is_read_leaves_the_others_to_say(self) -> None:
        held = self.worker("c" * 16)
        leaving, staying = record.Lease(held.entry.folder, "page-1"), record.Lease(held.entry.folder, "page-2")
        leaving.renew()
        staying.renew()
        listed = os.scandir

        class Listing:
            """The watch folder as listed a moment before its first holder drops its lease, that lease first."""

            def __init__(self, path: Path) -> None:
                with listed(path) as found:
                    self.found = sorted(found, key=lambda each: each.name != "page-1.lease")
                leaving.drop()

            def __enter__(self):
                return iter(self.found)

            def __exit__(self, *_exc) -> None:
                return None

        with mock.patch.object(record.os, "scandir", Listing):
            self.assertTrue(held.entry.watched(), "the other holder's lease watches it")
        self.assertTrue(held.entry.watched())
        staying.drop()
        self.assertFalse(held.entry.watched())

    def test_the_living_are_read_with_their_state_and_lease(self) -> None:
        held = self.worker("e" * 16, rss=42)
        record.Lease(held.entry.folder, "viewer").renew()
        record.admit("f" * 16, cap=8)  # starting: no record yet
        found = record.alive()
        self.assertEqual([(each.entry.key, each.state["rssMb"], each.watched) for each in found],
                         [("e" * 16, 42, True)])


class Ids(RecordCase):
    def test_an_id_s_path_round_trips_the_last_said_wins_and_a_cut_line_is_skipped(self) -> None:
        self.assertIsNone(record.ids_lookup("abc"))
        record.ids_append("abc", "/models/arm.xbf")
        record.ids_append("abc", "/models/arm.xbf")
        record.ids_append("def", "/models/base.xbf")
        self.assertEqual(record.ids_lookup("abc"), "/models/arm.xbf")
        lines = (self.root / record.IDS).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2, "saying the same again appends nothing")
        with open(self.root / record.IDS, "ab") as file:
            file.write(b'{"id": "abc", "pa')  # a writer killed mid-line
        record.ids_append("abc", "/elsewhere/arm.xbf")
        self.assertEqual(record.ids_lookup("abc"), "/elsewhere/arm.xbf")
        self.assertEqual(record.ids_lookup("def"), "/models/base.xbf")

    def test_an_id_forgotten_names_no_path_until_it_is_said_again_and_every_other_line_is_as_it_was(self) -> None:
        self.assertFalse(record.ids_forget("abc"), "none said yet: nothing to forget, and nothing written")
        self.assertFalse((self.root / record.IDS).exists() or (self.root / record.IDS_LOCK).exists())
        record.ids_append("abc", "/models/arm.xbf")
        record.ids_append("def", "/models/base.xbf", 3, "v1")
        with open(self.root / record.IDS, "ab") as file:
            file.write(b'{"id": "abc", "pa\n')  # a line a writer cut short, kept as it is
        record.ids_append("abc", "/elsewhere/arm.xbf")
        before = (self.root / record.IDS).read_bytes().splitlines(keepends=True)
        self.assertTrue(record.ids_forget("abc"))
        self.assertIsNone(record.ids_lookup("abc"))
        self.assertEqual(record.ids_said(), {"def": {"id": "def", "path": "/models/base.xbf", "parts": 3,
                                                     "version": "v1"}})
        self.assertEqual((self.root / record.IDS).read_bytes().splitlines(keepends=True), [before[1], before[2]])
        self.assertEqual(sorted(os.listdir(self.root)), sorted([record.IDS, record.IDS_LOCK]), "nothing left beside it")
        self.assertFalse(record.ids_forget("abc"), "forgotten already")
        record.ids_append("abc", "/models/arm.xbf")
        self.assertEqual(record.ids_lookup("abc"), "/models/arm.xbf", "said again by the next build")


if __name__ == "__main__":
    unittest.main()
