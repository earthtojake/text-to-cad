"""The worker contract the library and the server both state (``cad._engine.contract``): an order names the
Python it comes from; a contract that is not the server's is refused in one line naming which side to
update and to what release. A run's builds are its script's worker's, of its own release (``cad._engine.workers``):
no build of another release is said."""

from __future__ import annotations

import re
import sys
import tomllib
import unittest
from unittest import mock

from tests.python.support.paths import LIBRARY

from cad._engine import contract
from cad._state import places

OURS = {"protocol": 2, "format": "xbf/9", "kernel": "nanocct 8.0.2"}


def named(release: str, protocol: int) -> dict:
    return {"executable": "/env/bin/python", "prefix": "/env", "release": release,
            "contract": {**OURS, "protocol": protocol}}


class ContractTest(unittest.TestCase):
    def test_the_contract_is_the_worker_protocol_the_document_format_and_the_pinned_kernel(self) -> None:
        from cad._engine.previous import FORMAT

        self.assertEqual(contract.CONTRACT, {"protocol": contract.PROTOCOL, "format": FORMAT,
                                             "kernel": f"nanocct {contract.KERNEL}"})
        with (LIBRARY / "pyproject.toml").open("rb") as handle:
            pins = tomllib.load(handle)["project"]["optional-dependencies"]["build123d"]
        nanocct = next(pin for pin in pins if pin.startswith("nanocct"))
        # nanocct's version is OCCT's release and a build of the binding: 8.0.2.2 binds OCCT 8.0.2.
        low, high = re.fullmatch(r"nanocct>=(\d+\.\d+\.\d+)\.\d+,<(\d+\.\d+)", nanocct).groups()
        self.assertEqual(contract.KERNEL, low, "the kernel the contract states is the OCCT release the library pins")
        major, minor, _patch = low.split(".")
        self.assertEqual(high, f"{major}.{int(minor) + 1}", "one minor release of OCCT")

    def test_one_contract_is_never_refused_whatever_the_releases(self) -> None:
        for release in ("0.10.0", "0.10.2", "0.10.3"):
            self.assertIsNone(contract.refusal(named(release, 2), ours=OURS, server="0.10.2"))

    def test_an_older_cad_is_told_to_update_cad_here_to_the_server_s_release(self) -> None:
        self.assertEqual(contract.refusal(named("0.10.0", 1), ours=OURS, server="0.10.2"),
                         "cad here is 0.10.0, worker contract 1 (xbf/9, nanocct 8.0.2); the cad server 0.10.2 speaks contract 2 "
                         "(xbf/9, nanocct 8.0.2): update the cad package in this environment to 0.10.2, or run it with `cad run`")

    def test_a_newer_cad_is_told_to_update_cad_server_to_its_own_release(self) -> None:
        said = contract.refusal(named("0.10.3", 3), ours=OURS, server="0.10.2")
        self.assertEqual(said, "cad here is 0.10.3, worker contract 3 (xbf/9, nanocct 8.0.2); the cad server 0.10.2 speaks "
                               "contract 2 (xbf/9, nanocct 8.0.2): update this computer's cad, which runs the server, to 0.10.3")
        library = contract.refusal({}, ours=OURS, server="0.10.2")
        for line in (said, library):
            self.assertNotIn("\n", line)
            self.assertNotRegex(line, r"\b(pip|uv|uvx|install|text-to-cad)\b", "the packages named, no installer")

    def test_one_release_of_two_contracts_is_two_builds_of_it_which_no_update_mends(self) -> None:
        said = contract.refusal(named("0.10.2", 3), ours=OURS, server="0.10.2")
        self.assertEqual(said, "cad here is 0.10.2, worker contract 3 (xbf/9, nanocct 8.0.2); the cad server 0.10.2 speaks "
                               "contract 2 (xbf/9, nanocct 8.0.2): both are 0.10.2, but different builds of it: use one "
                               "build of both")

    def test_a_pre_release_or_development_build_is_ordered_and_named_with_no_update_that_cannot_reach_it(self) -> None:
        # PEP 440's order: a release's development builds, its pre-releases, the release, its post-releases.
        ordered = ["0.10.1.dev1", "0.10.1rc1.dev2", "0.10.1rc1", "0.10.1", "0.10.1.post1"]
        self.assertEqual(sorted(reversed(ordered), key=contract._order), ordered)
        self.assertTrue(contract.refusal(named("0.10.1rc1.dev2", 3), ours=OURS, server="0.10.0").endswith(
            ": update this computer's cad, which runs the server, to 0.10.1rc1.dev2"), "newer: the server's release named")
        self.assertTrue(contract.refusal(named("0.10.1rc1.dev2", 1), ours=OURS, server="0.10.1").endswith(
            ": update the cad package in this environment to 0.10.1, or run it with `cad run`"),
                        "older than the release it leads to")
        self.assertEqual(contract.notice("0.10.0", "0.10.1rc1"), "cad here is 0.10.1rc1; the cad server is 0.10.0: "
                                                                "update this computer's cad, which runs the server, to 0.10.1rc1")
        self.assertEqual(contract.notice("0.10.0", "0.10.1.post1"), "cad here is 0.10.1.post1; the cad server is 0.10.0: "
                                                                   "update this computer's cad, which runs the server, to 0.10.1.post1")

    def test_the_kernel_and_the_format_are_the_contract_too(self) -> None:
        for changed in ({"kernel": "nanocct 8.1.0"}, {"format": "xbf/10"}):
            theirs = {**named("0.11.0", 2), "contract": {**OURS, **changed}}
            self.assertTrue(contract.refusal(theirs, ours=OURS, server="0.10.2").endswith(
                "update this computer's cad, which runs the server, to 0.11.0"))

    def test_an_order_from_a_base_the_server_made_names_no_python(self) -> None:
        here = contract.interpreter()
        self.assertEqual((here["release"], here["contract"]), (contract.release(), contract.CONTRACT))
        base = {"executable": "/base/bin/python", "prefix": "/base", "root": "/"}
        with mock.patch.object(places, "HOME", base):
            self.assertIsNone(contract.interpreter(), "cad run's script is built in the server's own environment")
        # An environment of a model's own packages (``cad run --with``, a script's header): its Python.
        with mock.patch.object(places, "HOME", base), mock.patch.object(places, "EXTRAS", ("pandas", "scipy")):
            here = contract.interpreter()
        self.assertEqual(set(here), {"executable", "prefix", "release", "contract"})
        self.assertEqual(here["executable"], sys.executable)


if __name__ == "__main__":
    unittest.main()
