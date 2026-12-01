"""What a project's own conventions keep out of a share's source (``cad_server.ignored``), read with no git: held, in a
repository this test makes, to what ``git ls-files --cached --others --exclude-standard`` lists there -- nested
``.gitignore`` files and their negations, a folder skipped whole, ``info/exclude``, the person's global excludes file,
a file the index holds though a rule skips it, untracked files a rule does not skip -- and, beside it, the
``export-ignore`` attribute; and outside a repository, the ``.gitignore`` files by the same rules over the defaults
every template skips. The fixtures are made in a temporary folder."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.support.paths import add_sources

add_sources()

FILES = {
    "plate.py": "", "lib/__init__.py": "", "lib/sizes.py": "", "lib/cache.bin": "", "lib/keep.bin": "",
    "data/hole.json": "", "data/secret.json": "", "data/raw/a.csv": "", "data/raw/keep.csv": "",
    "build/out.step": "", "build/keep.step": "", "notes/todo.txt": "", "notes/archive/old.txt": "",
    "docs/guide.md": "", "pyproject.toml": "", "uv.lock": "", "local.cfg": "", "personal.txt": "",
    "tracked/ignored.py": "", "deep/a/b/c.tmp": "", "deep/a/b/c.py": "", "x[1].py": "", "spaced name.py": "",
}
GITIGNORE = {
    ".gitignore": "*.bin\n!lib/keep.bin\n/build/\n!build/keep.step\ndata/raw/\n!data/raw/keep.csv\n**/*.tmp\n"
                  "tracked/\nx\\[1\\].py\n",
    "data/.gitignore": "secret.json\n",
    "notes/.gitignore": "archive\n",
}


def _git(folder: Path, *args: str) -> str:
    return _ran(["git", "-c", "core.excludesFile=", *args], folder, {**os.environ, "GIT_CONFIG_NOSYSTEM": "1"})


def _ran(command: list[str], folder: Path, env: dict[str, str]) -> str:
    """What ``command`` prints, run in ``folder``; a failure says what it said."""
    done = subprocess.run(command, cwd=folder, capture_output=True, text=True, encoding="utf-8", env=env)
    if done.returncode != 0:
        raise AssertionError(f"{' '.join(command)} exited {done.returncode}: {done.stderr.strip()}")
    return done.stdout


class IgnoredTest(unittest.TestCase):
    def setUp(self) -> None:
        from cad_server.ignored import _repository

        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="ignored-")))
        self.addCleanup(shutil.rmtree, self.base, True)
        if _repository(self.base) is not None:  # a repository over the fixtures would bring its own rules
            self.skipTest(f"{self.base} lies in a git repository")
        self.home = self.base / "home"
        self.home.mkdir()
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home),
                                             "XDG_CONFIG_HOME": str(self.home / ".config")})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("GIT_CONFIG_GLOBAL", None)

    def project(self, name: str) -> Path:
        folder = self.base / name
        for path, text in {**FILES, **GITIGNORE}.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text, encoding="utf-8")
        return folder

    def listed(self, rules, folder: Path) -> list[str]:
        return sorted(Path(os.path.relpath(path, folder)).as_posix() for path in folder.rglob("*")
                      if path.is_file() and ".git" not in path.relative_to(folder).parts
                      and rules.skipped(path) is None)

    @unittest.skipIf(shutil.which("git") is None, "git compares what it lists; the rules need none")
    def test_in_a_repository_what_git_ls_files_lists_and_no_file_it_does_not(self) -> None:
        from cad_server.ignored import Rules

        folder = self.project("repo")
        _git(folder, "init", "-q")
        (folder / ".git" / "info").mkdir(exist_ok=True)
        (folder / ".git" / "info" / "exclude").write_text("local.cfg\n", encoding="utf-8")
        global_ignore = self.home / ".config" / "git" / "ignore"
        global_ignore.parent.mkdir(parents=True)
        global_ignore.write_text("personal.txt\n", encoding="utf-8")
        # A file a rule skips, held by the index all the same, and one added the other way round.
        _git(folder, "add", "-f", "tracked/ignored.py", "plate.py", "lib/sizes.py")
        listed = _ran(["git", "ls-files", "--cached", "--others", "--exclude-standard"], folder, dict(os.environ))
        expected = sorted(line for line in listed.splitlines() if not line.startswith('"'))
        self.assertIn("tracked/ignored.py", expected)
        self.assertNotIn("personal.txt", expected)
        self.assertEqual(self.listed(Rules(folder), folder), expected)
        # Each index version git writes reads the same, the path-compressed one among them.
        for version in ("2", "3", "4"):
            with self.subTest(version=version):
                _git(folder, "update-index", "--index-version", version)
                self.assertEqual(self.listed(Rules(folder), folder), expected)
        # A project below the repository's top: the top's rules hold there too.
        self.assertEqual(self.listed(Rules(folder / "lib"), folder / "lib"),
                         sorted(path[len("lib/"):] for path in expected if path.startswith("lib/")))

    def test_export_ignore_leaves_a_file_and_a_folder_out_as_an_archive_does(self) -> None:
        from cad_server.ignored import Rules

        folder = self.project("archived")
        (folder / ".git").mkdir()
        (folder / ".gitattributes").write_text("docs export-ignore\n*.lock export-ignore\nlib/keep.bin -export-ignore\n",
                                               encoding="utf-8")
        (folder / "lib" / ".gitattributes").write_text("sizes.py export-ignore\n", encoding="utf-8")
        rules = Rules(folder)
        for path, why in (("docs/guide.md", "export-ignore"), ("uv.lock", "export-ignore"),
                          ("lib/sizes.py", "export-ignore"), ("plate.py", None), ("lib/cache.bin", "ignored"),
                          ("lib/keep.bin", None)):
            self.assertEqual(rules.skipped(folder / path), why, path)

    def test_outside_a_repository_its_gitignore_files_and_the_defaults(self) -> None:
        from cad_server.ignored import Rules

        folder = self.project("loose")
        for path in (".venv/lib/x.py", "env2/pyvenv.cfg", "env2/lib/y.py", "__pycache__/a.pyc", ".env",
                     "node_modules/m/index.js", "lib/.DS_Store"):
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text("", encoding="utf-8")
        rules = Rules(folder)
        for path in (".venv/lib/x.py", "env2/lib/y.py", "env2/pyvenv.cfg", "__pycache__/a.pyc", ".env",
                     "node_modules/m/index.js", "lib/.DS_Store", "build/out.step", "data/secret.json",
                     "notes/archive/old.txt", "deep/a/b/c.tmp", "data/raw/a.csv", "x[1].py", "data/raw/keep.csv"):
            self.assertEqual(rules.skipped(folder / path), "ignored", path)
        for path in ("plate.py", "lib/keep.bin", "deep/a/b/c.py", "spaced name.py", "local.cfg"):
            self.assertIsNone(rules.skipped(folder / path), path)
        # A folder skipped is skipped whole: a later `!` takes nothing of it back, as in git.
        for path in ("build/keep.step", "data/raw/keep.csv"):
            self.assertEqual(rules.skipped(folder / path), "ignored", path)


    def oracle(self, name: str, files: list[str], rules: dict[str, str | bytes], *, config: tuple[str, ...] = (),
               setup=None) -> tuple[list[str], list[str]]:
        """What git lists of ``files`` in a repository of ``rules`` (``git ls-files``, less what ``git check-attr``
        says is export-ignore) and what ``Rules`` takes of them, sorted."""
        from cad_server.ignored import Rules

        folder = self.base / name
        folder.mkdir()
        _git(folder, "init", "-q")
        for key in config:
            _git(folder, "config", *key.split(" ", 1))
        for path in files:
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text("x", encoding="utf-8")
        for path, text in rules.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        if setup is not None:
            setup(folder)
        listed = set(_git(folder, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0"))
        told = _git(folder, "check-attr", "-z", "export-ignore", "--", *files).split("\0")
        archived = {told[index] for index in range(0, len(told) - 2, 3) if told[index + 2] == "set"}
        found = Rules(folder)
        return (sorted(path for path in files if path in listed and path not in archived),
                sorted(path for path in files if found.skipped(folder / path) is None))

    @unittest.skipIf(shutil.which("git") is None, "git is the oracle")
    def test_each_rule_git_reads_as_git_reads_it(self) -> None:
        cases = {
            "case-insensitive": (["Secret.py", "b.py", "Dir/X.py"], {".gitignore": "secret.py\ndir/\n"},
                                 ("core.ignorecase true",)),
            "posix classes": (["a1.py", "ab.py", "a .py", "aB.py"],
                              {".gitignore": "a[[:digit:]].py\na[[:space:]].py\na[[:upper:]].py\n"}, ()),
            "a form feed in a line": (["a\x0cb", "a", "b", "c"], {".gitignore": b"a\x0cb\n"}, ()),
            "a line separator in a line": (["a\u2028b", "c"], {".gitignore": "a\u2028b\n"}, ()),
            "a macro that sets export-ignore": (["a.py", "b.py"], {".gitattributes": "[attr]noexp export-ignore\n"
                                                                    "a.py noexp\n"}, ()),
            "a pattern of many stars": (["a" * 28, "a" * 27 + "b"], {".gitignore": "*a" * 14 + "b\n"}, ()),
            "a quoted attribute pattern": (["a b.py", "c.py"], {".gitattributes": '"a b.py" export-ignore\n'}, ()),
            "bytes, as git matches them": (["\u00e9.py", "e.py", "\u00e9\u00e9.py"],
                                           {".gitignore": "??.py\n[[:alpha:]][[:alpha:]].py\n"}, ()),
            "a macro of a macro": (["a.py", "b.py"], {".gitattributes": "[attr]m1 export-ignore\n[attr]m2 m1\na.py m2\n"},
                                   ()),
        }
        for name, (files, rules, config) in cases.items():
            if os.name == "nt":  # Windows holds no name with a control character (1 to 31): the case's others hold
                files = [path for path in files if not any(ord(character) < 32 for character in path)]
            with self.subTest(name):
                listed, taken = self.oracle(name.replace(" ", "-"), files, rules, config=config)
                self.assertEqual(taken, listed)

    @unittest.skipIf(shutil.which("git") is None, "git is the oracle")
    def test_another_repository_inside_the_project_is_none_of_its_files(self) -> None:
        def inner(folder: Path) -> None:
            _git(folder / "inner", "init", "-q")
            _git(folder / "module", "init", "-q")
            _git(folder / "module", "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-q", "--allow-empty",
                 "-m", "m")
            _git(folder, "update-index", "--add", "--cacheinfo",
                 f"160000,{_git(folder / 'module', 'rev-parse', 'HEAD').strip()},module")

        listed, taken = self.oracle("nested", ["inner/a.py", "inner/b.py", "module/c.py", "d.py"],
                                    {"inner/.gitignore": "a.py\n"}, setup=inner)
        self.assertEqual(taken, ["d.py"])
        self.assertEqual(listed, ["d.py"])

    @unittest.skipIf(shutil.which("git") is None, "git is the oracle")
    def test_the_system_configuration_and_a_value_on_its_sections_line_are_read(self) -> None:
        from cad_server.ignored import Rules

        system = self.base / "etc"
        system.mkdir()
        (system / "ignore").write_bytes(b"sys.py\n")
        # The path with "/", which git reads on every system: in a value of its configuration "\" begins an escape,
        # and git refuses the file for one it does not know (C:\Users holds "\U").
        (system / "gitconfig").write_bytes(f"[core] excludesFile = {(system / 'ignore').as_posix()}\n".encode())
        folder = self.base / "system"
        folder.mkdir()
        _git(folder, "init", "-q")
        for name in ("sys.py", "o.py"):
            (folder / name).write_bytes(b"x")
        # Git and the rules read one environment: this one's, the test's home, the system configuration the test's.
        with mock.patch.dict(os.environ, {"GIT_CONFIG_SYSTEM": str(system / "gitconfig")}):
            os.environ.pop("GIT_CONFIG_NOSYSTEM", None)
            listed = _ran(["git", "ls-files", "--others", "--exclude-standard"], folder, dict(os.environ)).split()
            rules = Rules(folder)
            taken = [name for name in ("o.py", "sys.py") if rules.skipped(folder / name) is None]
        self.assertEqual((taken, listed), (["o.py"], ["o.py"]))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "this platform makes no named pipe")
    def test_a_file_of_gits_that_is_no_regular_file_is_never_waited_on(self) -> None:
        from cad_server.ignored import Rules, Unreadable

        folder = self.base / "piped"
        (folder / ".git").mkdir(parents=True)
        os.mkfifo(folder / ".gitignore")
        found: dict[str, Any] = {}

        def judge() -> None:
            try:
                Rules(folder).skipped(folder / "a.py")
            except Unreadable as error:
                found["error"] = error

        worker = threading.Thread(target=judge, daemon=True)
        worker.start()
        worker.join(20)
        self.assertFalse(worker.is_alive(), "a pipe named .gitignore was waited on")
        self.assertIn("no regular file", str(found.get("error")))

    def test_outside_a_repository_the_defaults_skip_in_any_case(self) -> None:
        from cad_server.ignored import Rules

        folder = self.base / "loose-case"
        for path in ("VENV/x.py", "Node_Modules/m.js", ".ENV", "__PYCACHE__/a.py", "m.py"):
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text("", encoding="utf-8")
        rules = Rules(folder)
        self.assertEqual([path for path in ("VENV/x.py", "Node_Modules/m.js", ".ENV", "__PYCACHE__/a.py", "m.py")
                          if rules.skipped(folder / path) is None], ["m.py"])

    def test_a_pattern_takes_no_time_whatever_its_stars(self) -> None:
        import time

        from cad_server.ignored import Pattern

        pattern = Pattern.parse("*a" * 40 + "b", "")
        started = time.perf_counter()
        self.assertFalse(pattern.matches("a" * 200, False))
        self.assertLess(time.perf_counter() - started, 1.0)

    def test_a_file_of_gits_that_cannot_be_read_decides_nothing(self) -> None:
        from cad_server.ignored import Rules, Unreadable

        def repository(name: str) -> Path:
            folder = self.base / name
            (folder / ".git").mkdir(parents=True)
            (folder / "a.py").write_text("", encoding="utf-8")
            return folder

        folder = repository("config")
        (folder / ".git" / "config").write_text("[]\n", encoding="utf-8")
        with self.assertRaisesRegex(Unreadable, r"config cannot be read as git reads it"):
            Rules(folder)
        folder = repository("index")
        (folder / ".git" / "index").write_bytes(b"DIRC" + b"\x00\x00\x00\x02" + b"\xff\xff\xff\xff" + bytes(100))
        with self.assertRaisesRegex(Unreadable, r"index cannot be read as git reads it"):
            Rules(folder)
        folder = repository("ignore")
        (folder / ".gitignore").write_bytes(b"\xff\xfe*.py\n")
        with self.assertRaisesRegex(Unreadable, r"not UTF-8"):
            Rules(folder).skipped(folder / "a.py")
        folder = self.base / "worktree"
        folder.mkdir()
        (folder / ".git").write_text("gitdir: /nowhere/at/all\n", encoding="utf-8")
        with self.assertRaisesRegex(Unreadable, r"which is no folder"):
            Rules(folder)


if __name__ == "__main__":
    unittest.main()
