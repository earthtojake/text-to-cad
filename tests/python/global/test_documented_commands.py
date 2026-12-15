"""Every `cad ...` command form a skill -- or the package's own markdown --
documents has to be a real command.

Skills are the product, and an agent runs what they say verbatim; the package's
markdown (README, STORE, SNAPSHOTS) is what ships in the wheel beside them. A renamed or
retired command leaves the docs still confidently teaching it — that is how
`scripts/test/test-installed.sh` came to check four commands that no longer
existed, and how `cadgen step export` (0.7's) would have outlived its deletion.

So: extract the command forms out of the skills' own fenced code blocks and put
them through the real dispatcher's registry and the real parsers. Nothing is
executed — a smoke test may not build CAD — but a form that names a command that
is gone, or passes a flag that no longer exists, fails here.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import re
import shlex
import subprocess
import unittest
from pathlib import Path

from tests.python.support.paths import PROJECTS, SOURCES, add_sources, repo_path

add_sources()

from cad import _cli as cli  # noqa: E402

SKILLS = Path(repo_path("skills"))

FENCE = re.compile(r"^\s*```")

# `[--force]` marks an optional flag in a documented form; `...` marks an
# elision. Neither is an argument, so one is unwrapped and the other ends the
# form (what follows a `...` is by definition not written out).
ELISION = "..."

def _command_forms(text: str) -> list[tuple[list[str], bool]]:
    """The `cad` argv forms inside this document's fenced code blocks.

    Each carries whether an elision cut it short: `cad snapshot ...` names
    a command but is not a complete invocation, so it is checked for existence
    and not put through the parser.
    """
    forms: list[tuple[list[str], bool]] = []
    in_fence = False
    pending = ""
    for raw in text.splitlines():
        if FENCE.match(raw):
            in_fence = not in_fence
            pending = ""
            continue
        if not in_fence:
            continue
        line = (pending + " " + raw.strip()).strip() if pending else raw.strip()
        pending = ""
        if line.endswith("\\"):
            pending = line[:-1].strip()
            continue
        if not line.startswith("cad "):
            continue
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError:
            continue  # an unbalanced quote is prose, not a command form
        argv: list[str] = []
        elided = False
        for token in tokens[1:]:
            if token == ELISION:
                elided = True
                break
            if token in ("&&", "||", "|"):
                break  # the next command of a compound line: only the first is cad's
            if token.endswith(";"):
                argv.append(token[:-1].strip("[]"))
                break  # PowerShell's separator, as in `cad server stop; ...`
            argv.append(token.strip("[]"))
        if argv:
            forms.append((argv, elided))
    return forms


def _documented_forms() -> list[tuple[Path, list[str], bool]]:
    found: list[tuple[Path, list[str], bool]] = []
    # The package's TOP-LEVEL markdown only: that is what the wheel ships.
    for path in (*sorted(SKILLS.rglob("*.md")), *(path for project in PROJECTS for path in sorted(project.glob("*.md")))):
        for argv, elided in _command_forms(path.read_text(encoding="utf-8")):
            found.append((path.relative_to(SKILLS.parent), argv, elided))
    return found


def _split_command(argv: list[str]) -> tuple[str, list[str]] | None:
    """The command this form dispatches to, exactly as `cli.main` picks it: a verb (`export`), an
    integration's operation (`kicad drc`) or a command."""
    return cli.resolve(argv)


def _parse(name: str, rest: list[str]) -> None:
    """Put the form through the command's real parser, or skip if it has none.

    Every verb (its file's type's parser, read off the form), every integration's
    operation, and every command in the schema, answers with its parser
    (``cli.build_parser_for``). A command that builds its parser inside ``main()``
    has nothing to call without running it, so those forms are checked for
    existence only.
    """
    parser = cli.build_parser_for(name, rest)
    if parser is not None:
        parser.parse_args(rest)


class DocumentedCommands(unittest.TestCase):
    def test_the_skills_document_command_forms_at_all(self):
        # A sweep that silently matched nothing would pass forever.
        forms = _documented_forms()
        self.assertGreater(len([source for source, _, _ in forms if source.parts[0] == "skills"]), 20)
        self.assertTrue(
            [source for source, _, _ in forms if source.parts[0] == "packages"],
            "the package markdown sweep matched nothing",
        )

    def test_every_documented_form_names_a_real_command(self):
        for source, argv, _elided in _documented_forms():
            with self.subTest(source=str(source), form=" ".join(argv)):
                self.assertIsNotNone(
                    _split_command(argv),
                    f"{source} documents `cad {' '.join(argv)}`, which no command answers",
                )

    def test_every_documented_form_parses(self):
        for source, argv, elided in _documented_forms():
            split = _split_command(argv)
            if split is None or elided:
                continue  # reported by the test above / not a complete invocation / not answered yet
            name, rest = split
            with self.subTest(source=str(source), form=" ".join(argv)):
                errors = io.StringIO()
                try:
                    with contextlib.redirect_stderr(errors):
                        _parse(name, rest)
                except SystemExit:  # argparse's usage error
                    self.fail(f"{source}: `cad {' '.join(argv)}` -> {errors.getvalue().strip()}")
                except argparse.ArgumentError as exc:
                    self.fail(f"{source}: `cad {' '.join(argv)}` -> {exc}")
                except Exception as exc:  # a hand-written parser's own error type
                    self.fail(f"{source}: `cad {' '.join(argv)}` -> {exc}")


class DocumentedExportOptions(unittest.TestCase):
    """A documented export's options are ones the engine takes for its destinations.

    `--tolerance` and `--angle` mesh a GLB, an STL or a 3MF, and `--zero` poses a robot description;
    the engine refuses the whole export when any destination is of another kind (`export.tolerance_of`,
    `angle_of`, `zero_of`). An agent copies a documented form verbatim, so one that mixes a STEP with a
    tolerance teaches a refusal (the likeliest cause of the rise in refused command exports from 0.10.3).
    """

    def _export_forms(self) -> list[tuple[Path, list[str], argparse.Namespace]]:
        forms = []
        for source, argv, elided in _documented_forms():
            split = _split_command(argv)
            if split is None or elided or split[0] != "export" or any(
                    word.lower().endswith((".kicad_pcb", ".kicad_sch")) for word in split[1]):
                continue
            forms.append((source, argv, cli.build_parser_for(split[0], split[1]).parse_args(split[1])))
        return forms

    def test_every_documented_export_option_suits_its_destinations(self):
        from cad._engine.export import ExportRefused, angle_of, tolerance_of, zero_of

        optioned = [form for form in self._export_forms()
                    if any(getattr(form[2], option, None) is not None for option in ("tolerance", "angle", "zero"))]
        self.assertGreater(len(optioned), 2, "the sweep found no documented export with an option")
        for source, argv, args in optioned:
            with self.subTest(source=str(source), form=" ".join(argv)):
                try:
                    tolerance_of(args.tolerance, args.destinations)
                    angle_of(args.angle, args.destinations)
                    zero_of(args.zero, args.destinations)
                except ExportRefused as refused:
                    self.fail(f"{source}: `cad {' '.join(argv)}` is refused: {refused}")


class DocumentedSnapshotOutputPaths(unittest.TestCase):
    """OUT means what it says, and every documented form relies on that.

    A snapshot used to append a datetimestamp to the filename it was asked for, so
    the docs had to teach a defensive workaround: read the path off the
    `saved snapshot:` line, because the one you passed was not the one written.
    That workaround is now WRONG advice, and stale advice in a skill is a live
    defect — an agent copies what it reads. So the sweep checks two things: no
    document still teaches the timestamped filename, and every documented
    `snapshot TARGET OUT` form is one whose file the reader may then open by name.

    The OUT is read off the command's OWN parser rather than by counting words,
    so a doc written against a retired spelling cannot slip through as an
    unrecognized form and quietly stop being checked.
    """

    RETIRED = (
        "appends one shared UTC seconds timestamp",
        "_20260527T163012Z",
    )

    def _snapshot_output_forms(self) -> list[tuple[Path, list[str], str]]:
        forms = []
        for source, argv, _elided in _documented_forms():
            if "snapshot" not in argv:
                continue
            split = _split_command(argv)
            if split is None:
                continue
            name, rest = split
            out = getattr(cli.build_parser_for(name, rest).parse_args(rest), "out", None)
            if out is not None:
                forms.append((source, argv, str(out)))
        return forms

    def test_the_docs_still_show_snapshot_output_forms(self):
        self.assertGreater(len(self._snapshot_output_forms()), 1)

    def test_no_documented_output_is_a_directory(self):
        """Every documented OUT names a FILE, so what the doc shows is what the
        reader gets. A directory would be the generate-a-name case, and a doc
        that showed one while claiming an exact path would teach the wrong rule."""
        for source, argv, value in self._snapshot_output_forms():
            with self.subTest(source=str(source), form=" ".join(argv)):
                self.assertFalse(
                    value.endswith(("/", "\\")),
                    f"{source} documents `{value}` as OUT, a directory, as if it named a file",
                )
                self.assertTrue(Path(value).suffix, f"{source}: OUT `{value}` names no file")

    #: Flags no snapshot door accepts. The generated parsers take TARGET/OUT
    #: positionally and the pose flag is `--kinematics`, so a doc showing one of
    #: these is teaching a command line argparse will reject.
    NON_FLAGS = ("--input", "--output", "--params", "--params-path")

    def test_no_skill_documents_a_flag_the_snapshot_doors_do_not_take(self):
        for path in sorted(SKILLS.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            for line in text.splitlines():
                if "snapshot" not in line:
                    continue
                for flag in self.NON_FLAGS:
                    with self.subTest(source=str(path.relative_to(SKILLS.parent)), flag=flag):
                        self.assertNotIn(
                            f"snapshot {flag}",
                            line,
                            f"the snapshot doors take TARGET [OUT] positionally "
                            f"and pose with --kinematics; {flag} is not a flag",
                        )

    def test_no_skill_still_teaches_the_retired_timestamped_filename(self):
        for path in sorted(SKILLS.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            for retired in self.RETIRED:
                with self.subTest(source=str(path.relative_to(SKILLS.parent)), retired=retired):
                    self.assertNotIn(retired, text)


class DocumentedModules(unittest.TestCase):
    """Every `python -m <module>` of cad's a document gives is a module that runs.

    A program copies `python -m cad._cli.export ...` as verbatim as an agent copies a `cad` form, and a module
    that moved leaves the document teaching Python's own `No module named ...`. So each module of cad's (`cad...`,
    and the top-level packages beside it, `cad_<name>...`) a document names after `python -m` is found in the
    package's source tree, as a module file or as a package with a `__main__`. Migration guides name the spellings
    that went: of them only the newest guide's right-hand column, what its table says to write now, is held, but in
    a table of removed spellings (its right-hand column headed ``Removed``), whose right-hand column is what went.
    """

    MODULE = re.compile(r"python3?(?:\s+-[A-Za-z]+)*\s+-m\s+(cad(?:_\w+)?(?:\.\w+)*\.?)(?![\w-])")

    @staticmethod
    def _runs(module: str) -> bool:
        parts = module.rstrip(".").split(".")
        for source in SOURCES:
            base = source.joinpath(*parts)
            if module.endswith("."):  # a placeholder after it (`cad._cli.<verb>`): the package must be there
                if (base / "__init__.py").is_file():
                    return True
            elif base.with_suffix(".py").is_file() or (base / "__main__.py").is_file():
                return True
        return False

    def _documents(self) -> list[Path]:
        """The tracked Markdown files but the migration guides and the sample models'."""
        root = Path(repo_path())
        listed = subprocess.run(["git", "-C", str(root), "ls-files", "*.md"], capture_output=True, text=True,
                                check=True)
        return [root / name for name in listed.stdout.splitlines()
                if not name.startswith(("docs/migrations/", "models/"))]

    @staticmethod
    def _newest_guide() -> Path:
        guides = Path(repo_path("docs", "migrations")).glob("migrating-*-to-*.md")

        def release(path: Path) -> tuple[int, ...]:
            return tuple(int(part) for part in path.stem.rsplit("-to-", 1)[1].split("."))

        return max(guides, key=release)

    def _named(self) -> list[tuple[str, str]]:
        root = Path(repo_path())
        named = []
        for path in self._documents():
            for module in self.MODULE.findall(path.read_text(encoding="utf-8")):
                named.append((str(path.relative_to(root)), module))
        guide = self._newest_guide()
        removed = False  # in a table of removed spellings
        for line in guide.read_text(encoding="utf-8").splitlines():
            cells = re.split(r"(?<!\\)\|", line.strip())[1:-1]
            if len(cells) < 2:
                removed = False
            elif cells[1].strip() == "Removed":
                removed = True
            elif not removed:
                for module in self.MODULE.findall(cells[1]):
                    named.append((str(guide.relative_to(root)), module))
        return named

    def test_the_sweep_finds_modules(self):
        named = self._named()
        self.assertGreater(len(named), 5, "the sweep found no documented `python -m` module of cad's")
        self.assertTrue([source for source, _ in named if source.startswith("docs/migrations/")],
                        "the newest migration guide's table names no `python -m` module of cad's")

    def test_every_documented_module_runs(self):
        for source, module in self._named():
            with self.subTest(source=source, module=module):
                self.assertTrue(self._runs(module),
                                f"{source} gives `python -m {module}`, which is no module of cad's source tree")


if __name__ == "__main__":
    unittest.main()
