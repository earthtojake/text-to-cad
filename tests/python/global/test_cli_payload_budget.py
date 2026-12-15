"""stdout is an agent's context window, so payload size is a feature with a budget.

A parts inventory once grew with the model: on a 600-part assembly it was 294 KB (~73k tokens),
38% of it indentation. So no command's module pretty-prints JSON to stdout.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.python.support.paths import add_repo_path, repo_path

add_repo_path("packages/cad/src")

class CompactStdoutTests(unittest.TestCase):
    """No CLI pretty-prints JSON to stdout. Indentation was 38% of a 294 KB payload."""

    # Every source that writes JSON to stdout. `cad artifact` and `dxf artifact` were
    # missed by the first pass of this test and were still pretty-printing.
    STDOUT_JSON_SOURCES = (
        # `cad requirement --json`: the requirement, its indexes and find-links.
        "packages/cad/src/cad/_cli/requirement.py",
        # `cad doctor --json`: each check of the report.
        "packages/cad/src/cad/_cli/doctor.py",
        # `cad cache prune --json`: what it removed and freed, by kind, and what it kept and why.
        "packages/cad/src/cad/_cli/cache.py",
        # Every command's failure under --json: the contract's one document.
        "packages/cad/src/cad/_cli/errors.py",
        # The checks' Result dataclasses.
        "packages/cad/src/cad/results.py",
        # `cad push --json`: each file's name, revision and links on the remote, and what travelled.
        "packages/cad/src/cad/_cli/push.py",
        # `cad clone --json`: the files it wrote, the script that builds them, and what built them.
        "packages/cad/src/cad/_cli/clone.py",
        # `cad login --json` and `cad logout --json`: the account signed in to or out of, or the sign-in pending.
        "packages/cad/src/cad/_cli/login.py",
        "packages/cad/src/cad/_cli/logout.py",
        # `cad list --json`: the home's read of a place, a row a file; `cad delete --json`: what it forgot.
        "packages/cad/src/cad/_cli/list_.py",
        "packages/cad/src/cad/_cli/delete.py",
        # `cad build --remote --json` and a verb on a document's link under --json: the command's own JSON, as the
        # remote answered it, and a refusal's with what the remote said beside it.
        "packages/cad/src/cad/_cli/remote.py",
        # A manufacturing check refused before it ran (`cad dfm part.stl --process cnc --json`).
        "packages/cad/src/cad/_cli/document_types.py",
        # Every GENERATED CLI (`cadgen <format> <verb>`) serializes its Result
        # here rather than in its own module, so one entry covers all of them.
        "packages/cad/src/cad/_cli/from_function.py",
    )
    # In the command's folder, outside its budget as they were before they moved there: the engine's verbs as a
    # module (``python -m cad._cli.engine_verbs``), and the docs site's reference, written to a file.
    OUTSIDE = ("packages/cad/src/cad/_cli/engine_verbs.py", "packages/cad/src/cad/_cli/reference.py")

    def test_the_source_list_covers_every_json_emitting_cli(self):
        """A new JSON-emitting CLI must be added above, or it is silently unchecked.

        The list is hand-written, which is how `cad artifact` and `dxf artifact` went
        unchecked the first time. Derive the expectation instead: anything under
        `cad._cli` that serialises JSON is in scope, plus the generated-CLI
        serializer every `<format> <verb>` command prints through.
        """
        repo = Path(repo_path("."))
        cli_dir = Path(repo_path("packages/cad/src/cad/_cli"))
        sources = [
            *cli_dir.rglob("*.py"),
            Path(repo_path("packages/cad/src/cad/_cli/from_function.py")),
        ]
        emitters = {
            path.relative_to(repo).as_posix()
            for path in sources
            if "json.dumps" in path.read_text(encoding="utf-8")
        }
        missing = emitters - set(self.STDOUT_JSON_SOURCES) - set(self.OUTSIDE)
        self.assertFalse(missing, f"add these to STDOUT_JSON_SOURCES: {sorted(missing)}")

    def test_no_indented_json_reaches_stdout(self):
        for rel in self.STDOUT_JSON_SOURCES:
            with self.subTest(source=rel):
                source = Path(repo_path(rel)).read_text(encoding="utf-8")
                offenders = [
                    line.strip()
                    for line in source.splitlines()
                    # A descriptor written to a FILE may be indented -- it is an artifact,
                    # not output. Only stdout is budgeted.
                    if "indent=" in line and "json.dump" in line and "handle" not in line
                ]
                self.assertEqual([], offenders, f"{rel} pretty-prints JSON")


if __name__ == "__main__":
    unittest.main()
