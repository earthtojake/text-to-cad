"""No cad entry point restarts the interpreter to pin ``PYTHONHASHSEED``.

There used to be one, and it cost a whole second interpreter on every cold
drawing build. Drawing bytes were content-addressed while ezdxf's emitted order
followed string hashing, so a cold ``@dxf`` run re-ran itself with the seed
pinned — first from the retired `dxf gen` dispatch, then from the ``@dxf``
decorator, and briefly from a ``cadgen dxf build`` engine path. The re-run also
had a Windows hazard of its own (issue #245: ``os.execv`` does not quote, so an
interpreter path containing a space arrived as two arguments).

That whole apparatus is deleted. The engine's DXF export (``cad._engine.export.dxf``)
makes DXF bytes a function of the drawing's geometry — layers sorted by name, edges
sorted by geometric content, ezdxf's volatile provenance pinned, and its CLASSES
registry (the actual seed-sensitive part) sorted — so the seed cannot reach the file.

The engine's daemon is in scope too. Workers once were spawned with the seed pinned,
which was the same ritual by another route, and worse in one way: a worker whose seed
differed from every other process was a standing warm/cold divergence, ready to hide
the next ordering bug rather than reveal it.

This guard exists because the re-exec is easy to reintroduce and expensive:
it would silently double the cold cost of every drawing, and nothing else in
the suite would notice. If a genuine need for a stable seed ever returns, fix
the ordering that depends on it instead.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
LIBRARY = REPO_ROOT / "packages/cad/src/cad"
SERVER = REPO_ROOT / "packages/cad/src/cad_server"

# Named explicitly rather than globbed: a glob over the packages would sweep in modules
# that legitimately spawn other programs. These are the places a build or the viewer starts -- the
# front door, a model script reaching its worker, the commands, the client starting the
# viewer, the viewer service, the worker and the worker's build.
ENTRY_POINT_SOURCES = [
    SERVER / "cli/__init__.py",
    LIBRARY / "_engine/model.py",
    SERVER / "engine/cli.py",
    LIBRARY / "_engine/client.py",
    SERVER / "engine/service.py",
    LIBRARY / "_engine/worker.py",
    LIBRARY / "_engine/build.py",
]


# The one re-run an entry point may make, and why: a ``cad`` command that had to wait for cad's own update to replace
# its files (``cad_server.cli._in_use``) runs again from its start on macOS and Linux, so none of it runs on files of
# two releases. It happens only then, never on a build's path, and pins no seed.
RERUNS = {SERVER / "cli/__init__.py": 1}


def _entry_point_sources() -> list[Path]:
    return [path for path in ENTRY_POINT_SOURCES if path.is_file()]


def _strip_comments(source: str) -> str:
    """Drop comments and docstrings: these files are free to EXPLAIN the deletion."""
    without_comments = re.sub(r"#[^\n]*", "", source)
    return re.sub(r'"""(?:.|\n)*?"""', "", without_comments)


class NoHashSeedReExecTest(unittest.TestCase):
    def test_every_named_entry_point_exists(self) -> None:
        self.assertEqual(
            [path.name for path in _entry_point_sources()],
            [path.name for path in ENTRY_POINT_SOURCES],
            "a named entry point moved; point this guard at its new home",
        )

    def test_no_entry_point_pins_the_hash_seed(self) -> None:
        offenders = [
            str(path.relative_to(REPO_ROOT))
            for path in _entry_point_sources()
            if "PYTHONHASHSEED" in _strip_comments(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(
            [],
            offenders,
            "an entry point pins PYTHONHASHSEED again. DXF byte-determinism is "
            "engineered in cad._engine.export.dxf; a seed re-exec would double "
            "every cold drawing build to hide an ordering bug instead of fixing it.",
        )

    def test_no_entry_point_re_execs_the_interpreter(self) -> None:
        offenders = [
            str(path.relative_to(REPO_ROOT))
            for path in _entry_point_sources()
            if len(re.findall(
                r"\bos\.execv|subprocess\.run\(\s*\[\s*sys\.executable\s*,\s*\*?sys\.argv",
                _strip_comments(path.read_text(encoding="utf-8")),
            )) > RERUNS.get(path, 0)
        ]
        self.assertEqual([], offenders, "an entry point restarts itself; it should not need to")


if __name__ == "__main__":
    unittest.main()
