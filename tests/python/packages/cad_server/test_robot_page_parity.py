"""The viewer's page resolves a robot description itself, where no engine is behind it, with a port of
``cad_server.robot_payload`` (``packages/core/src/lib/urdf/robotDescription.js``). The two are held to one
fixture: the descriptions of ``packages/core/src/lib/urdf/__fixtures__/descriptions`` and ``expected.json``, what
the engine resolves each to, which the page's test holds the port to with no Python. Here the committed file is
held to a fresh read, so a change to the payload, its validators or a description regenerates it
(``make_expected.py``), and the port then follows it."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

from tests.python.support.paths import REPO_ROOT, add_repo_path
from tests.python.support.tmp_root import temporary_directory

add_repo_path("packages/cad/src")

FIXTURES = REPO_ROOT / "packages" / "core" / "src" / "lib" / "urdf" / "__fixtures__" / "descriptions"


class ThePagesRobotFixturesAreCurrent(unittest.TestCase):
    def test_the_committed_payloads_and_refusals_are_what_the_engine_resolves_now(self) -> None:
        spec = importlib.util.spec_from_file_location("robot_page_fixtures", FIXTURES / "make_expected.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        folder = temporary_directory(prefix="robot-page-")
        self.addCleanup(folder.cleanup)
        found = module.expected_payloads(Path(folder.name))
        committed = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))
        regenerate = "regenerate with packages/core/src/lib/urdf/__fixtures__/descriptions/make_expected.py"
        self.assertEqual(list(committed), list(found), f"expected.json names other cases: {regenerate}")
        for name, case in found.items():
            self.assertEqual(committed[name], json.loads(json.dumps(case)), f"expected.json is stale for {name}: {regenerate}")

    def test_the_fixtures_hold_a_payload_and_a_refusal_of_each_kind(self) -> None:
        committed = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))
        kinds = {case["payload"]["kind"] for case in committed.values() if "payload" in case}
        self.assertEqual(kinds, {"urdf", "srdf"})
        refused = {name.rsplit(".", 1)[1] for name, case in committed.items() if "refused" in case}
        self.assertEqual(refused, {"urdf", "srdf"})


if __name__ == "__main__":
    unittest.main()
