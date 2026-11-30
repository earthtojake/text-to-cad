"""A large answer compressed for a browser that takes it (``cad_server.viewer.compressed``): the coding is the
browser's choice, zstd first where the standard library has it, and the bytes decode to the body."""

from __future__ import annotations

import gzip
import importlib.util
import unittest

from cad_server.viewer.compressed import chosen, encode


class Codings(unittest.TestCase):
    def test_the_coding_is_the_browsers_choice_zstd_first(self) -> None:
        # zstd where the standard library has it: from Python 3.14 (``compression.zstd``); on 3.13, the floor, gzip.
        zstd = importlib.util.find_spec("compression") is not None
        self.assertEqual(chosen("gzip, deflate, br, zstd"), "zstd" if zstd else "gzip")
        self.assertEqual(chosen("gzip, deflate"), "gzip")
        self.assertEqual(chosen("*"), "gzip")
        for accept in ("", "identity", "gzip;q=0", "br"):
            with self.subTest(accept=accept):
                self.assertIsNone(chosen(accept))
        data = b'{"items":[' + b'[1.25,2.5],' * 4000 + b'[0,0]]}'
        self.assertEqual(gzip.decompress(encode(data, "gzip")), data)


if __name__ == "__main__":
    unittest.main()
