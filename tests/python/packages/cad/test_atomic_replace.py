"""Every rename cad makes retries the Windows errors that are worth retrying.

A file is written to a temp file and renamed into place. On a Windows SMB share that rename can
lose to ``WinError 32`` -- the redirector still holds the handle Python just closed (issue #241:
8 workers failed every time on a NAS, one worker succeeded). This pins the policy for every
rename, because hardening one moves the failure to the next.

The second is a held DESTINATION: NTFS refuses a rename over a file another process has open with
``WinError 5``, which is how two processes writing one file -- each reading back what it just wrote
-- failed a byte-identical save on the Windows runner.
"""

from __future__ import annotations

import os
import re
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import REPO_ROOT, SOURCES, add_sources

add_sources()

from cad._internal import atomic_replace


def sharing_violation() -> PermissionError:
    error = PermissionError(13, "file is being used by another process")
    error.winerror = atomic_replace.WINDOWS_SHARING_VIOLATION
    return error


def access_denied() -> PermissionError:
    error = PermissionError(13, "Access is denied")
    error.winerror = atomic_replace.WINDOWS_ACCESS_DENIED
    return error


class ReplaceAtomicTest(unittest.TestCase):
    def test_a_sharing_violation_is_retried_until_it_wins(self) -> None:
        attempts = []

        def flaky(source, target):
            attempts.append((source, target))
            if len(attempts) < 3:
                raise sharing_violation()

        with mock.patch.object(atomic_replace.os, "replace", side_effect=flaky), \
             mock.patch.object(atomic_replace.time, "sleep") as sleep:
            atomic_replace.replace_atomic("from.tmp", "to.glb")

        self.assertEqual(3, len(attempts))
        self.assertEqual(
            [(0.05,), (0.1,)],
            [call.args for call in sleep.call_args_list],
            "the backoff must grow, and must not sleep after the winning attempt",
        )


    def test_it_gives_up_rather_than_hanging(self) -> None:
        # A rename that cannot win inside the window is not a deferred close. Failing beats a
        # build that retries forever.
        error = sharing_violation()
        with mock.patch.object(atomic_replace.os, "replace", side_effect=error), \
             mock.patch.object(atomic_replace.time, "sleep") as sleep:
            with self.assertRaises(PermissionError) as raised:
                atomic_replace.replace_atomic("from.tmp", "to.glb")
        self.assertIs(error, raised.exception, "the original error must survive the retries")
        self.assertEqual(len(atomic_replace.RETRY_DELAYS_SECONDS), sleep.call_count)

    def test_every_other_error_surfaces_at_once(self) -> None:
        # "to.glb" does not exist: a denial with no file at the target is a real one.
        for winerror in (5, 2, None):
            error = PermissionError(13, "denied")
            if winerror is not None:
                error.winerror = winerror
            with self.subTest(winerror=winerror):
                with mock.patch.object(atomic_replace.os, "replace", side_effect=error), \
                     mock.patch.object(atomic_replace.time, "sleep") as sleep:
                    with self.assertRaises(PermissionError):
                        atomic_replace.replace_atomic("from.tmp", "to.glb")
                sleep.assert_not_called()

    def test_a_denial_onto_an_existing_file_is_a_held_destination_and_is_retried(self) -> None:
        """What NTFS answers a rename over a file another process has open.

        Two builds of one model publish the same record, entries and document, and each reads
        back what it wrote, so the loser of the race finds the winner's read open on its target.
        That ``5`` is a handle about to close, not a denial.
        """
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            source = Path(temp_dir) / "record.tmp"
            source.write_bytes(b"new")
            target = Path(temp_dir) / "record"
            target.write_bytes(b"old")
            attempts = []
            real_replace = os.replace

            def held_twice(src, dst):
                attempts.append(src)
                if len(attempts) <= 2:
                    raise access_denied()
                real_replace(src, dst)

            with mock.patch.object(atomic_replace.os, "replace", side_effect=held_twice), \
                 mock.patch.object(atomic_replace.time, "sleep") as sleep:
                atomic_replace.replace_atomic(source, target)

            self.assertEqual(b"new", target.read_bytes())
            self.assertEqual(3, len(attempts))
            self.assertEqual([(0.05,), (0.1,)], [call.args for call in sleep.call_args_list])

    def test_a_denial_onto_a_directory_surfaces_at_once(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            target = Path(temp_dir) / "in-the-way"
            target.mkdir()
            error = access_denied()
            with mock.patch.object(atomic_replace.os, "replace", side_effect=error), \
                 mock.patch.object(atomic_replace.time, "sleep") as sleep:
                with self.assertRaises(PermissionError) as raised:
                    atomic_replace.replace_atomic(Path(temp_dir) / "from.tmp", target)
            self.assertIs(error, raised.exception)
            sleep.assert_not_called()

    def test_a_destination_held_past_both_ladders_reports_the_denial(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            source = Path(temp_dir) / "record.tmp"
            source.write_bytes(b"new")
            target = Path(temp_dir) / "record"
            target.write_bytes(b"old")
            error = access_denied()
            with mock.patch.object(atomic_replace.os, "replace", side_effect=error) as replace, \
                 mock.patch.object(atomic_replace.time, "sleep"):
                with self.assertRaises(PermissionError) as raised:
                    atomic_replace.replace_atomic(source, target)
            self.assertIs(error, raised.exception)
            self.assertEqual(2 * (len(atomic_replace.RETRY_DELAYS_SECONDS) + 1), replace.call_count)
            self.assertEqual(b"old", target.read_bytes())

    def test_an_exhausted_ladder_retries_from_a_copy_the_server_has_not_seen(self) -> None:
        """Issue #274 after 0.4.13, and the gate run on #283.

        The remeasured tail is long and thin (p99 265 ms, max 797 ms), so a bigger window only
        creeps. The violation is pinned to the handle the server holds on the temp file, and a
        copy carries no handle of its own.
        """
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            source = Path(temp_dir) / "artifact.glb.tmp"
            source.write_bytes(b"glTF")
            target = Path(temp_dir) / "artifact.glb"
            seen = []
            real_replace = os.replace

            def blocked_until_a_new_file(src, dst):
                seen.append(Path(src).name)
                if len(seen) <= len(atomic_replace.RETRY_DELAYS_SECONDS) + 1:
                    raise sharing_violation()
                real_replace(src, dst)

            with mock.patch.object(atomic_replace.os, "replace",
                                   side_effect=blocked_until_a_new_file), \
                 mock.patch.object(atomic_replace.time, "sleep"):
                atomic_replace.replace_atomic(source, target)

            self.assertEqual(b"glTF", target.read_bytes())
            first_ladder = set(seen[: len(atomic_replace.RETRY_DELAYS_SECONDS) + 1])
            self.assertEqual(1, len(first_ladder), "the first ladder must reuse one file")
            self.assertNotIn(
                seen[-1], first_ladder,
                "the retry must use a file the server has never seen",
            )
            self.assertTrue(seen[-1].endswith(".tmp"), seen[-1] + " must stay gitignored")
            self.assertEqual([target.name], [q.name for q in Path(temp_dir).iterdir()])

    def test_the_copy_survives_a_pinned_source(self) -> None:
        """The rescue must not depend on deleting the file that blocked the rename.

        That delete hits the same handle, so requiring it would abort the retry in exactly the
        case it was written for.
        """
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            source = Path(temp_dir) / "artifact.glb.tmp"
            source.write_bytes(b"glTF")
            target = Path(temp_dir) / "artifact.glb"
            seen = []
            real_replace = os.replace
            real_unlink = Path.unlink

            def blocked_until_a_new_file(src, dst):
                seen.append(Path(src).name)
                if len(seen) <= len(atomic_replace.RETRY_DELAYS_SECONDS) + 1:
                    raise sharing_violation()
                real_replace(src, dst)

            def pinned_unlink(self, missing_ok=False):
                if self.name == source.name:
                    raise sharing_violation()
                return real_unlink(self, missing_ok=missing_ok)

            with mock.patch.object(atomic_replace.os, "replace",
                                   side_effect=blocked_until_a_new_file), \
                 mock.patch.object(atomic_replace.time, "sleep"), \
                 mock.patch.object(Path, "unlink", pinned_unlink):
                atomic_replace.replace_atomic(source, target)

            self.assertEqual(b"glTF", target.read_bytes())

    def test_the_rescue_is_bounded_and_reports_the_rename_failure(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            source = Path(temp_dir) / "artifact.glb.tmp"
            source.write_bytes(b"glTF")
            target = Path(temp_dir) / "artifact.glb"
            error = sharing_violation()

            with mock.patch.object(atomic_replace.os, "replace", side_effect=error) as replace, \
                 mock.patch.object(atomic_replace.time, "sleep"):
                with self.assertRaises(PermissionError) as raised:
                    atomic_replace.replace_atomic(source, target)

            self.assertIs(error, raised.exception, "the original error must survive")
            self.assertEqual(
                2 * (len(atomic_replace.RETRY_DELAYS_SECONDS) + 1),
                replace.call_count,
                "two ladders, then give up -- a build that retries forever is worse",
            )
            # Both the copy and the original are cleaned up when the delete is permitted; only
            # a genuinely pinned file survives, which the case above covers.
            self.assertEqual(
                [], [q.name for q in Path(temp_dir).iterdir()],
                "the copy must not be left behind",
            )

    def test_a_source_that_cannot_be_copied_reports_the_rename_failure(self) -> None:
        error = sharing_violation()
        with mock.patch.object(atomic_replace.os, "replace", side_effect=error), \
             mock.patch.object(atomic_replace.time, "sleep"), \
             mock.patch.object(atomic_replace.shutil, "copyfile", side_effect=OSError("pinned")):
            with self.assertRaises(PermissionError) as raised:
                atomic_replace.replace_atomic("from.tmp", "to.glb")
        self.assertIs(error, raised.exception)


class WriteBytesAtomicTest(unittest.TestCase):
    def test_it_writes_through_a_temp_file_in_the_SAME_directory(self) -> None:
        # A temp file on another volume would turn the rename into a copy, which is not atomic.
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            target = Path(temp_dir) / "nested" / "artifact.glb"
            seen = {}

            real_replace = os.replace

            def record(source, destination):
                seen["source_parent"] = Path(source).parent
                real_replace(source, destination)

            with mock.patch.object(atomic_replace.os, "replace", side_effect=record):
                atomic_replace.write_bytes_atomic(target, b"glTF")

            self.assertEqual(b"glTF", target.read_bytes())
            self.assertEqual(target.parent, seen["source_parent"])

    def test_the_temp_file_does_not_survive_a_failure(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            target = Path(temp_dir) / "artifact.glb"
            with mock.patch.object(atomic_replace.os, "replace", side_effect=OSError("nope")):
                with self.assertRaises(OSError):
                    atomic_replace.write_bytes_atomic(target, b"glTF")
            self.assertEqual([], list(Path(temp_dir).iterdir()), "a temp file was left behind")

    def test_a_pinned_temp_file_may_survive_rather_than_mask_the_failure(self) -> None:
        """Knowingly weaker than the case above, and the better half of the trade.

        On Windows the handle that refuses the rename refuses the delete too. Letting that
        escape replaces the rename failure with a cleanup error, and aborts the rescue in
        exactly the case it was written for. Today that case leaks the file AND fails the
        build, so both halves improve.
        """
        import tempfile

        with tempfile.TemporaryDirectory(prefix="cad-atomic-") as temp_dir:
            target = Path(temp_dir) / "artifact.glb"
            with mock.patch.object(atomic_replace.os, "replace", side_effect=sharing_violation()), \
                 mock.patch.object(atomic_replace.time, "sleep"), \
                 mock.patch.object(atomic_replace.shutil, "copyfile", side_effect=OSError("pinned")), \
                 mock.patch.object(Path, "unlink", side_effect=sharing_violation()):
                with self.assertRaises(PermissionError) as raised:
                    atomic_replace.write_bytes_atomic(target, b"glTF")
            self.assertEqual(
                atomic_replace.WINDOWS_SHARING_VIOLATION,
                raised.exception.winerror,
                "the rename failure must reach the caller, not the cleanup failure",
            )


# The modules allowed a bare ``os.replace``, by their path from the repository's root, and why.
EXEMPT = {
    # The go-between of a start outside a Windows app package: run by its file, isolated, it imports the standard
    # library alone, so not the helper. Its one rename moves its own answer under a name nobody holds before it is
    # there, and it waits out a scanner's moment itself.
    "packages/cad/src/cad/_engine/handoff.py",
    # A member's memory watchdog: run by its file with the standard library alone, so not the helper. Its one rename
    # writes why it ended the member, under a name nobody holds before it is there, and it waits out a scanner's
    # moment itself.
    "packages/cad/src/cad/_engine/watchdog.py",
    # cad's update worker: its rename writes no file. It moves a running cad.exe aside, under a name of its own, before
    # uv runs, and puts it back where uv left none. A rename that fails is skipped on purpose: uv then meets the file,
    # and the worker's repair follows.
    "packages/cad/src/cad/_update/updater.py",
    # BRIDGE-ONLY: the global install moves the cad command of 0.10.0 to 0.11.11 aside before uv runs, and back where
    # uv failed. Its rename writes no file either. The helper's fallback would copy the command and leave it where it
    # was, so uv would refuse; a rename that fails is skipped, and uv then says why it refused.
    "packages/cad/src/cad/_update/tool_install.py",
}
RENAMES = re.compile(r"\bos\.replace\(|\.replace\(\s*target")


def renames_directly(path: Path) -> bool:
    return bool(RENAMES.search(re.sub(r"#[^\n]*", "", path.read_text(encoding="utf-8"))))


class ReadTextTest(unittest.TestCase):
    """A reader of a file another process renames over: refused for that moment on Windows, it reads again."""

    def setUp(self) -> None:
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "record.json"
        self.path.write_text('{"at": 5}', encoding="utf-8")

    def refused(self, times: int | None):
        """``Path.read_text`` of the file refused ``times`` reads (every read: None), as Windows refuses it."""
        real, self.reads = Path.read_text, 0

        def read_text(path, *args, **kwargs):
            if path == self.path:
                self.reads += 1
                if times is None or self.reads <= times:
                    raise sharing_violation()
            return real(path, *args, **kwargs)

        return mock.patch.object(Path, "read_text", read_text)

    def test_a_read_refused_for_a_moment_is_read_again(self) -> None:
        with self.refused(2), mock.patch.object(atomic_replace.time, "sleep") as sleep:
            self.assertEqual(atomic_replace.read_text_atomic(self.path), '{"at": 5}')
        self.assertEqual(self.reads, 3)
        self.assertEqual([call.args for call in sleep.call_args_list], [(0.05,), (0.1,)])

    def test_a_read_refused_throughout_raises_the_refusal_after_about_a_second(self) -> None:
        with self.refused(None), mock.patch.object(atomic_replace.time, "sleep") as sleep:
            with self.assertRaises(PermissionError):
                atomic_replace.read_text_atomic(self.path)
        self.assertEqual(self.reads, len(atomic_replace.READ_PAUSES) + 1)
        self.assertAlmostEqual(sum(call.args[0] for call in sleep.call_args_list), 1.0)

    def test_a_missing_file_raises_at_once(self) -> None:
        self.path.unlink()
        with mock.patch.object(atomic_replace.time, "sleep") as sleep, self.assertRaises(FileNotFoundError):
            atomic_replace.read_text_atomic(self.path)
        sleep.assert_not_called()


class EveryRenameGoesThroughTheHelperTest(unittest.TestCase):
    """The point of the helper: one policy, not one per writer.

    Hardening a single rename is what left the reporter's next build to fail somewhere else, so
    a direct ``os.replace`` in any of the packages is the regression this test exists to catch.
    """

    def test_no_module_renames_directly(self) -> None:
        offenders = []
        for path in sorted(path for source in SOURCES for path in source.rglob("*.py")):
            if path.name == "atomic_replace.py" or "__pycache__" in path.parts:
                continue
            if path.relative_to(REPO_ROOT).as_posix() in EXEMPT:
                continue
            if renames_directly(path):
                offenders.append(str(path.relative_to(REPO_ROOT)))
        self.assertEqual(
            [],
            offenders,
            "use cad._internal.atomic_replace.replace_atomic: a bare os.replace loses to "
            "WinError 32 on an SMB share (issue #241)",
        )

    def test_each_exemption_still_holds_a_direct_rename(self) -> None:
        for name in sorted(EXEMPT):
            with self.subTest(name=name):
                path = REPO_ROOT / name
                self.assertTrue(path.is_file(), f"{name} is gone: drop its exemption")
                self.assertTrue(renames_directly(path), f"{name} no longer renames directly: drop its exemption")


if __name__ == "__main__":
    unittest.main()
