"""The CAD views' capability (``cad._mcp.capability``): the user's one key, kept in their state folder."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cad._mcp import capability
from cad._state.folder import Folder


class CapabilityTest(unittest.TestCase):
    def setUp(self) -> None:
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state, ignore_errors=True)
        patched = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.state)})
        patched.start()
        self.addCleanup(patched.stop)
        self.file = self.state / capability.CAPABILITY

    def test_the_first_makes_it_the_user_s_alone_and_every_one_after_reads_it(self) -> None:
        key = capability.users()
        self.assertRegex(key, r"^[A-Za-z0-9_-]{43}$")
        self.assertEqual(self.file.read_text(encoding="ascii"), key + "\n")
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual([capability.users() for _ in range(3)], [key] * 3)

    def test_of_two_made_at_once_both_hand_out_the_one_kept(self) -> None:
        # Another ``cad mcp`` makes the key between this one's read that found none and its own make.
        made = Folder.create

        def raced(folder, inside, data, mode=0o600):
            made(folder, inside, b"K" * 43 + b"\n", mode)
            return made(folder, inside, data, mode)

        with mock.patch.object(Folder, "create", raced):
            self.assertEqual(capability.users(), "K" * 43)
        self.assertEqual(capability.users(), "K" * 43)

    @unittest.skipIf(os.name == "nt", "a file's owner and mode are POSIX's")
    def test_a_key_others_may_read_or_none_can_be_kept_is_none_and_its_log_names_no_key(self) -> None:
        key = capability.users()
        self.file.chmod(0o644)
        with self.assertLogs("cad._mcp", "WARNING") as said:
            self.assertIsNone(capability.users())
        self.assertIn("is not this user's alone (mode 0644)", said.output[0])
        self.assertNotIn(key, "".join(said.output))
        self.assertEqual(self.file.read_text(encoding="ascii"), key + "\n", "never replaced")
        self.file.unlink()
        self.file.parent.chmod(0o500)  # a folder this process may not write
        self.addCleanup(self.file.parent.chmod, 0o700)
        if os.access(self.file.parent, os.W_OK):
            self.skipTest("this user writes any folder (root)")
        with self.assertLogs("cad._mcp", "WARNING"):
            self.assertIsNone(capability.users())

    def test_a_file_that_holds_no_key_is_none(self) -> None:
        self.file.parent.mkdir(parents=True)
        Folder(self.state).create(capability.CAPABILITY, b"not a key\n")
        with self.assertLogs("cad._mcp", "WARNING") as said:
            self.assertIsNone(capability.users())
        self.assertIn("holds no key", said.output[0])


if __name__ == "__main__":
    unittest.main()
