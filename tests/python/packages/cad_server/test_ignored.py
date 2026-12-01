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
import unittest
from pathlib import Path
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
    return subprocess.run(["git", "-c", "core.excludesFile=", *args], cwd=folder, check=True, capture_output=True,
                          text=True, encoding="utf-8", env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"}).stdout


class IgnoredTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="ignored-")))
        self.addCleanup(shutil.rmtree, self.base, True)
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
        expected = sorted(line for line in subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=folder, check=True,
            capture_output=True, text=True, encoding="utf-8").stdout.splitlines()
            if not line.startswith('"'))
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


if __name__ == "__main__":
    unittest.main()
