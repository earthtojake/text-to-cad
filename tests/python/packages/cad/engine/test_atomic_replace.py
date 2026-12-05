"""The engine's rename waits out a Windows handle about to close and nothing else, as cad's
own does (``tests/python/packages/cad/test_atomic_replace.py`` holds that policy)."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cad._engine import atomic_replace


def refusal(winerror: int) -> PermissionError:
    error = PermissionError(13, "refused")
    error.winerror = winerror
    return error


class ReplaceAtomicTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="cad-engine-rename-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.source = self.folder / ".part.tmp.xbf"
        self.source.write_bytes(b"new")
        self.target = self.folder / "part.xbf"

    def test_a_sharing_violation_is_waited_out(self) -> None:
        real, attempts = os.replace, []

        def flaky(source, target):
            attempts.append(source)
            if len(attempts) < 3:
                raise refusal(atomic_replace.WINDOWS_SHARING_VIOLATION)
            real(source, target)

        with mock.patch.object(atomic_replace.os, "replace", side_effect=flaky), \
                mock.patch.object(atomic_replace.time, "sleep") as sleep:
            atomic_replace.replace_atomic(self.source, self.target)
        self.assertEqual(b"new", self.target.read_bytes())
        self.assertEqual([(0.05,), (0.1,)], [call.args for call in sleep.call_args_list])

    def test_a_held_destination_is_waited_out_and_a_denial_with_no_file_there_is_not(self) -> None:
        real, attempts = os.replace, []

        def held_once(source, target):
            attempts.append(source)
            if len(attempts) < 2:
                raise refusal(atomic_replace.WINDOWS_ACCESS_DENIED)
            real(source, target)

        self.target.write_bytes(b"old")
        with mock.patch.object(atomic_replace.os, "replace", side_effect=held_once), \
                mock.patch.object(atomic_replace.time, "sleep"):
            atomic_replace.replace_atomic(self.source, self.target)
        self.assertEqual(b"new", self.target.read_bytes())

        error = refusal(atomic_replace.WINDOWS_ACCESS_DENIED)
        with mock.patch.object(atomic_replace.os, "replace", side_effect=error), \
                mock.patch.object(atomic_replace.time, "sleep") as sleep:
            with self.assertRaises(PermissionError):
                atomic_replace.replace_atomic(self.folder / "absent.tmp", self.folder / "absent")
        sleep.assert_not_called()

    def test_an_exhausted_ladder_retries_from_a_fresh_copy_then_gives_up(self) -> None:
        real, seen = os.replace, []

        def blocked_until_a_new_file(source, target):
            seen.append(Path(source).name)
            if Path(source) == self.source:
                raise refusal(atomic_replace.WINDOWS_SHARING_VIOLATION)
            real(source, target)

        with mock.patch.object(atomic_replace.os, "replace", side_effect=blocked_until_a_new_file), \
                mock.patch.object(atomic_replace.time, "sleep"):
            atomic_replace.replace_atomic(self.source, self.target)
        self.assertEqual(b"new", self.target.read_bytes())
        self.assertNotEqual(self.source.name, seen[-1])
        self.assertEqual([self.target.name], [entry.name for entry in self.folder.iterdir()])

        self.source.write_bytes(b"newer")
        error = refusal(atomic_replace.WINDOWS_SHARING_VIOLATION)
        with mock.patch.object(atomic_replace.os, "replace", side_effect=error) as replace, \
                mock.patch.object(atomic_replace.time, "sleep"):
            with self.assertRaises(PermissionError) as raised:
                atomic_replace.replace_atomic(self.source, self.target)
        self.assertIs(error, raised.exception)
        self.assertEqual(2 * (len(atomic_replace.RETRY_DELAYS_SECONDS) + 1), replace.call_count)


if __name__ == "__main__":
    unittest.main()


class StagingTest(unittest.TestCase):
    """Every engine writer stages its file in a folder made beside the target for it alone: a
    name no one knows first, closed to others, so a link or file someone else left in the target's
    folder is never written through or moved into place."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="cad-engine-staging-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    @unittest.skipIf(os.name == "nt", "Windows keeps a read-only flag, no mode")
    def test_a_file_put_over_another_keeps_that_one_s_mode_a_read_only_one_too(self) -> None:
        import stat

        for mode in (0o444, 0o640, 0o600):
            with self.subTest(mode=f"{mode:o}"):
                target = self.folder / f"part-{mode:o}.xbf"
                target.write_bytes(b"before")
                os.chmod(target, mode)
                written, _size = atomic_replace.put(target, lambda staged: staged.write_bytes(b"after"))
                self.assertTrue(written)
                self.assertEqual(target.read_bytes(), b"after")
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), mode)
        new = self.folder / "new.xbf"
        atomic_replace.put(new, lambda staged: staged.write_bytes(b"made"))
        umask = os.umask(0)
        os.umask(umask)
        self.assertEqual(stat.S_IMODE(new.stat().st_mode), 0o666 & ~umask, "a new file: the mode the system gives")

    def test_a_stage_is_in_a_private_folder_of_its_own_that_goes_with_the_block(self) -> None:
        target = self.folder / "part.glb"
        with atomic_replace.staging(target) as stage:
            self.assertEqual(stage.name, target.name)
            self.assertEqual(stage.parent.parent, self.folder)
            self.assertTrue(stage.parent.name.startswith(".part.") and stage.parent.name.endswith(".tmp"))
            if os.name != "nt":
                self.assertEqual(stage.parent.stat().st_mode & 0o077, 0)
            stage.write_bytes(b"glTF")
            atomic_replace.replace_atomic(stage, target)
        self.assertEqual(target.read_bytes(), b"glTF")
        self.assertEqual(sorted(path.name for path in self.folder.iterdir()), ["part.glb"])

    def test_a_killed_writer_s_staging_folder_goes_with_the_next_write_once_it_is_stale(self) -> None:
        target = self.folder / "view.png"
        stale, fresh, other = (self.folder / name for name in
                               (".view.abcd1234.tmp", ".view.wxyz5678.tmp", ".viewer.abcd1234.tmp"))
        for left in (stale, fresh, other):
            left.mkdir()
            (left / "view.png").write_bytes(b"half a picture")
        old = time.time() - atomic_replace.STALE_SECONDS - 60
        os.utime(stale, (old, old))
        os.utime(other, (old, old))  # another target's: only its own writer sweeps it
        with atomic_replace.staging(target) as stage:
            stage.write_bytes(b"PNG")
            atomic_replace.replace_atomic(stage, target)
        self.assertEqual(sorted(path.name for path in self.folder.iterdir()),
                         [".view.wxyz5678.tmp", ".viewer.abcd1234.tmp", "view.png"])
        os.utime(fresh, (old, old))
        self.assertEqual(atomic_replace.put(target, lambda path: path.write_bytes(b"PNG")), (False, 3))
        self.assertEqual(sorted(path.name for path in self.folder.iterdir()), [".viewer.abcd1234.tmp", "view.png"])

    def test_a_target_whose_stem_leaves_its_staging_folder_no_room_is_staged_under_a_digest_of_it(self) -> None:
        target = self.folder / f"{'n' * 250}.xbf"  # 254 bytes: a legal name on ext4, APFS and NTFS
        try:
            target.write_bytes(b"")
            target.unlink()
        except OSError:
            self.skipTest("this folder takes no name this long")
        with atomic_replace.staging(target) as stage:
            self.assertEqual(stage.name, target.name)
            self.assertEqual(stage.parent.parent, self.folder)
            self.assertLessEqual(len(os.fsencode(stage.parent.name)), atomic_replace.NAME_MAX)
            self.assertRegex(stage.parent.name, r"^\.cad-[0-9a-f]{16}\.[a-z0-9_]{8}\.tmp$")
        self.assertEqual(atomic_replace.put(target, lambda path: path.write_bytes(b"made")), (True, 4))
        self.assertEqual(target.read_bytes(), b"made")

        stale = self.folder / f".{atomic_replace._staged_stem(target)}.abcd1234.tmp"
        stale.mkdir()
        old = time.time() - atomic_replace.STALE_SECONDS - 60
        os.utime(stale, (old, old))
        self.assertEqual(atomic_replace.put(target, lambda path: path.write_bytes(b"made again")), (True, 10))
        self.assertEqual([path.name for path in self.folder.iterdir()], [target.name], "a killed writer's swept")
        self.assertEqual(atomic_replace._staged_stem(self.folder / f"{'n' * 241}.xbf"), "n" * 241, "room: its own")

    def test_a_folder_that_takes_no_new_file_is_told_before_anything_is_written_and_nothing_is_left(self) -> None:
        import errno

        target = self.folder / "part.step"
        self.assertFalse(atomic_replace.refusing(target), "a folder this user writes")
        self.assertFalse(atomic_replace.refusing(self.folder / "absent" / "part.step"), "a folder the write makes")
        denied = PermissionError(errno.EACCES, "denied")
        # Where the system says it takes none (off Windows), or always (on Windows), a staging folder answers.
        with mock.patch.object(atomic_replace.os, "access", return_value=False), \
                mock.patch.object(atomic_replace.tempfile, "mkdtemp", side_effect=denied):
            self.assertTrue(atomic_replace.refusing(target))
        with mock.patch.object(atomic_replace.os, "access", return_value=False):
            self.assertFalse(atomic_replace.refusing(target), "a staging folder made there: it takes one")
        self.assertEqual(list(self.folder.iterdir()), [], "nothing left behind")

    @unittest.skipIf(os.name == "nt", "a symbolic link another user leaves is a POSIX folder's")
    def test_writers_never_write_through_or_move_a_link_left_at_a_predictable_name(self) -> None:
        import threading

        from cad._engine import snapshot
        from cad._engine.export import dxf

        kept = self.folder / "kept.txt"
        kept.write_text("MARKER", encoding="utf-8")
        planted = []
        for name in (f".view.{os.getpid()}.tmp.png", f".plan.{os.getpid()}.{threading.get_ident()}.tmp.dxf"):
            link = self.folder / name
            link.symlink_to(kept)
            planted.append(link)
        snapshot.write_png(self.folder / "view.png", b"\x89PNG\r\n\x1a\nfixture")
        with mock.patch.object(dxf, "dxf_bytes", return_value=b"0\nEOF\n"):
            dxf.write(object(), self.folder / "plan.dxf")
        self.assertEqual(kept.read_text(encoding="utf-8"), "MARKER")
        self.assertTrue(all(link.is_symlink() for link in planted))
        self.assertEqual((self.folder / "view.png").read_bytes(), b"\x89PNG\r\n\x1a\nfixture")
        self.assertFalse((self.folder / "view.png").is_symlink())
        self.assertEqual((self.folder / "plan.dxf").read_bytes(), b"0\nEOF\n")
