"""What a project's own conventions keep out of what it shares, read as git reads them, with no git: a share's source
(``sharing.source_files``) is what the build used, less what these rules skip.

- **In a git repository** (a folder at or over the file holds a ``.git``: a folder, or a file naming one, as a
  worktree's and a submodule's do): exactly what ``git ls-files --cached --others --exclude-standard`` lists. A file
  the index holds goes whatever ignores it (``tracked``: the index read as git writes it, versions 2 to 4, SHA-1 or
  SHA-256 objects, a sparse index's folders); any other is skipped where git skips it: the ``.gitignore`` of every
  folder from the repository's top down to it, ``$GIT_DIR/info/exclude`` and the person's global excludes file
  (``core.excludesFile`` of the repository's, the person's and ``GIT_CONFIG_GLOBAL``'s configuration, else
  ``$XDG_CONFIG_HOME/git/ignore``), each by git's rules (``Pattern``): the last pattern that matches decides, a
  deeper file's over a shallower's, a ``.gitignore``'s over ``info/exclude``'s over the global file's, and nothing in
  a folder that is skipped is taken back by a later ``!``.
- **Not in one**: the ``.gitignore`` files from the project's folder down, by the same rules, over the defaults every
  template skips (``DEFAULTS``: virtual environments -- and any folder holding a ``pyvenv.cfg`` --, ``__pycache__``,
  ``node_modules``, ``.env``, editor and OS clutter).
- **Both**: a file whose ``export-ignore`` attribute is set (``.gitattributes`` from the top down, then
  ``$GIT_DIR/info/attributes``), on it or on a folder over it, as ``git archive`` and every archive of a repository
  leave it out.

Nothing else: no other ignore file (``.dockerignore``, ``.npmignore``, ripgrep's ``.ignore``: each another tool's),
nothing looked for in a file's contents, no ``include`` of a git configuration followed. Every file is read as bytes
and decoded as UTF-8, as git reads them; one that cannot be read is no rule.
"""

from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

__all__ = ["DEFAULTS", "Pattern", "Rules", "tracked"]

#: What a project outside a git repository skips beside its ``.gitignore`` files: what every template skips.
DEFAULTS = (".git/", ".venv/", "venv/", "__pycache__/", "node_modules/", ".env", ".env.*", "*.pyc", ".DS_Store",
            "Thumbs.db", "desktop.ini", "*.swp", "*.swo", "*~", ".idea/", ".vscode/", ".mypy_cache/",
            ".pytest_cache/", ".ruff_cache/", ".tox/", ".ipynb_checkpoints/")


@dataclass(frozen=True)
class Pattern:
    """One line of an ignore file (or an attributes file's pattern), as git reads it: matched against a path relative
    to ``base`` (the folder of the file it is in, ``/`` separated, ``""`` its top); a pattern with no ``/`` but a
    trailing one matches a name at any depth, one with a ``/`` the path from ``base``; ``negated`` (a leading ``!``),
    ``folder`` (a trailing ``/``: a folder alone)."""

    base: str
    regex: re.Pattern[str]
    negated: bool
    folder: bool
    anywhere: bool

    @classmethod
    def parse(cls, line: str, base: str, *, negation: bool = True) -> Pattern | None:
        """The pattern of ``line``, or None for a blank line, a comment, or what git takes for none."""
        line = line.rstrip("\n").rstrip("\r")
        if not line or line.startswith("#"):
            return None
        # Trailing spaces go, but one escaped by a backslash.
        while line.endswith(" ") and not line.endswith("\\ "):
            line = line[:-1]
        if not line:
            return None
        negated = False
        if line.startswith("!"):
            if not negation:
                return None
            negated, line = True, line[1:]
        elif line.startswith("\\!") or line.startswith("\\#"):
            line = line[1:]
        folder = line.endswith("/") and not line.endswith("\\/")
        if folder:
            line = line.rstrip("/")
        if not line:
            return None
        anywhere = "/" not in line
        line = line.lstrip("/")
        try:
            regex = re.compile(_translate(line), re.DOTALL)
        except re.error:
            return None
        return cls(base, regex, negated, folder, anywhere)

    def matches(self, path: str, is_folder: bool) -> bool:
        """Whether it matches ``path`` (``/`` separated, from the repository's or the project's top)."""
        if self.folder and not is_folder:
            return False
        if self.base:
            if not path.startswith(self.base + "/"):
                return False
            path = path[len(self.base) + 1:]
        target = path.rsplit("/", 1)[-1] if self.anywhere else path
        return self.regex.fullmatch(target) is not None


def _translate(glob: str) -> str:
    """A git wildmatch pattern as a regular expression: ``*`` and ``?`` never cross a ``/``, ``**`` between slashes (or
    at either end) any number of folders, ``[...]`` a class (``!`` or ``^`` negating it), ``\\`` a literal."""
    out, index, size = [], 0, len(glob)
    while index < size:
        character = glob[index]
        if character == "*":
            if glob.startswith("**", index):
                before = index == 0 or glob[index - 1] == "/"
                after = index + 2 == size or glob[index + 2] == "/"
                if before and after:
                    if index + 2 == size:
                        out.append(".*")  # a trailing /**: everything inside
                        index += 2
                        continue
                    out.append("(?:.*/)?")  # **/ : no folder, or any number of them
                    index += 3
                    continue
            out.append("[^/]*")
            while index < size and glob[index] == "*":
                index += 1
            continue
        if character == "?":
            out.append("[^/]")
        elif character == "[":
            end = index + 1
            if end < size and glob[end] in "!^":
                end += 1
            if end < size and glob[end] == "]":
                end += 1
            while end < size and glob[end] != "]":
                end += 1
            if end >= size:
                out.append(re.escape(character))
            else:
                inner = glob[index + 1:end]
                negate = inner[:1] in ("!", "^")
                inner = inner[1:] if negate else inner
                inner = inner.replace("\\", "\\\\").replace("[", "\\[")
                out.append(f"(?!/)[{'^' if negate else ''}{inner}]")
                index = end
        elif character == "\\" and index + 1 < size:
            index += 1
            out.append(re.escape(glob[index]))
        else:
            out.append(re.escape(character))
        index += 1
    return "".join(out)


def _lines(path: Path) -> list[str]:
    try:
        return path.read_bytes().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _repository(at: Path) -> tuple[Path, Path] | None:
    """The git repository ``at`` lies in: its top (the folder that holds its ``.git``) and its git folder (the
    ``.git`` folder, or the one a ``.git`` file names: a worktree's, a submodule's); None outside one."""
    for folder in (at, *at.parents):
        marker = folder / ".git"
        if marker.is_dir():
            return folder, marker
        if marker.is_file():
            text = "".join(_lines(marker)).strip()
            if text.startswith("gitdir:"):
                named = Path(text[len("gitdir:"):].strip())
                return folder, (named if named.is_absolute() else (folder / named)).resolve()
    return None


def _common(git: Path) -> Path:
    """A worktree's git folder's shared one (its ``commondir``), where the configuration and ``info`` are."""
    told = "".join(_lines(git / "commondir")).strip()
    return (git / told).resolve() if told else git


def _config(path: Path) -> dict[str, str]:
    """The ``core`` and ``extensions`` values a git configuration file sets, by ``section.key`` in lower case: the
    standard layout alone (no ``include``, no subsection)."""
    found: dict[str, str] = {}
    section = ""
    for raw in _lines(path):
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("["):
            section = line[1:line.find("]")].strip().split()[0].lower() if "]" in line else ""
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if value.startswith('"') and value.endswith('"') and len(value) > 1:
            value = value[1:-1]
        else:
            value = re.split(r"\s[#;]", value)[0].strip()
        found[f"{section}.{key.strip().lower()}"] = value
    return found


def _global_configs() -> list[Path]:
    home = Path(os.path.expanduser("~"))
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    given = os.environ.get("GIT_CONFIG_GLOBAL")
    return [Path(given)] if given else [xdg / "git" / "config", home / ".gitconfig"]


def tracked(top: Path, git: Path) -> set[str] | None:
    """The paths the repository's index holds (``/`` separated, from its top), a sparse index's folders as their path
    and a ``/``; None where it holds none this can read (none, or a layout git has not written)."""
    try:
        data = (git / "index").read_bytes()
    except OSError:
        return None
    if len(data) < 12 or data[:4] != b"DIRC":
        return None
    version, count = struct.unpack(">II", data[4:12])
    if version not in (2, 3, 4):
        return None
    config = {**_config(_common(git) / "config"), **_config(git / "config.worktree")}
    hashed = 32 if config.get("extensions.objectformat", "").lower() == "sha256" else 20
    found: set[str] = set()
    at, previous = 12, b""
    try:
        for _ in range(count):
            start = at
            at += 40 + hashed
            flags = struct.unpack(">H", data[at:at + 2])[0]
            at += 2
            if version >= 3 and flags & 0x4000:
                at += 2
            if version == 4:
                strip, shift = data[at] & 0x7F, data[at] & 0x80
                at += 1
                while shift:
                    strip = ((strip + 1) << 7) | (data[at] & 0x7F)
                    shift = data[at] & 0x80
                    at += 1
                end = data.index(b"\0", at)
                name = previous[:len(previous) - strip] + data[at:end]
                at = end + 1
            else:
                end = data.index(b"\0", at)
                name = data[at:end]
                at = start + ((end - start + 8) & ~7)
            previous = name
            found.add(name.decode("utf-8", errors="replace"))
    except (IndexError, ValueError, struct.error):
        return None
    return found


class Rules:
    """What a project at ``root`` shares of its files, by the rules of the module: ``skipped(path)`` says why a file
    there (absolute) is left out, or None."""

    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(os.path.abspath(root))
        found = _repository(self.root)
        self.top, self.git = found if found is not None else (self.root, None)
        self.index = tracked(self.top, self.git) if self.git is not None else None
        self._ignores: dict[str, list[Pattern]] = {}
        self._attributes: dict[str, list[Pattern]] = {}
        self._venvs: dict[str, bool] = {}
        self.outer: list[Pattern] = []  # the global file's, then info/exclude's: below every .gitignore
        self.last: list[tuple[Pattern, bool | None]] = []  # info/attributes': over every .gitattributes
        if self.git is not None:
            common = _common(self.git)
            configs = [*_global_configs(), common / "config"]
            excludes = ""
            for config in configs:
                excludes = _config(config).get("core.excludesfile", excludes)
            home = Path(os.path.expanduser("~"))
            xdg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
            global_file = Path(os.path.expanduser(excludes)) if excludes else xdg / "git" / "ignore"
            if not global_file.is_absolute():
                global_file = self.top / global_file
            for source in (global_file, common / "info" / "exclude"):
                self.outer += [pattern for line in _lines(source) if (pattern := Pattern.parse(line, "")) is not None]
            self.last = self._attributes_of(common / "info" / "attributes", "")
        else:
            self.outer = [pattern for line in DEFAULTS if (pattern := Pattern.parse(line, "")) is not None]

    def _relative(self, path: str | os.PathLike[str]) -> str:
        return Path(os.path.relpath(os.path.abspath(path), self.top)).as_posix()

    def _ignore_file(self, folder: str) -> list[Pattern]:
        if folder not in self._ignores:
            self._ignores[folder] = [pattern for line in _lines(self.top / folder / ".gitignore")
                                     if (pattern := Pattern.parse(line, folder)) is not None]
        return self._ignores[folder]

    @staticmethod
    def _attributes_of(path: Path, base: str) -> list[tuple[Pattern, bool | None]]:
        found = []
        for line in _lines(path):
            fields = line.strip().split()
            if not fields or fields[0].startswith("#") or fields[0].startswith("[attr]"):
                continue
            pattern = Pattern.parse(fields[0], base, negation=False)
            if pattern is None:
                continue
            for field in fields[1:]:
                if field in ("export-ignore", "-export-ignore", "!export-ignore"):
                    found.append((pattern, True if field == "export-ignore" else False if field[0] == "-" else None))
        return found

    def _attribute_file(self, folder: str) -> list[tuple[Pattern, bool | None]]:
        if folder not in self._attributes:
            self._attributes[folder] = self._attributes_of(self.top / folder / ".gitattributes", folder)
        return self._attributes[folder]

    def _folders(self, relative: str) -> list[str]:
        """The folders from the top down to the one ``relative`` lies in, each as its path from the top."""
        parts = relative.split("/")[:-1]
        return ["", *("/".join(parts[:end]) for end in range(1, len(parts) + 1))]

    def _ignored(self, relative: str, is_folder: bool, folders: list[str]) -> bool:
        decided = False
        for pattern in [*self.outer, *(pattern for folder in folders for pattern in self._ignore_file(folder))]:
            if pattern.matches(relative, is_folder):
                decided = not pattern.negated
        return decided

    def _venv(self, folder: str) -> bool:
        if folder not in self._venvs:
            self._venvs[folder] = (self.top / folder / "pyvenv.cfg").is_file()
        return self._venvs[folder]

    def _export_ignored(self, relative: str, folders: list[str]) -> bool:
        parts = relative.split("/")
        for depth in range(1, len(parts) + 1):
            path, is_folder = "/".join(parts[:depth]), depth < len(parts)
            decided: bool | None = None
            for pattern, value in [*(found for folder in folders[:depth] for found in self._attribute_file(folder)),
                                   *self.last]:
                if pattern.matches(path, is_folder):
                    decided = value
            if decided:
                return True
        return False

    def skipped(self, path: str | os.PathLike[str]) -> str | None:
        """Why the project skips the file at ``path`` (absolute, under its top), in a few words, or None where it
        shares it: ``ignored`` by git's rules (or, outside a repository, by its ``.gitignore`` files and the
        defaults), or ``export-ignore``."""
        relative = self._relative(path)
        if relative.startswith("../"):
            return "outside"
        folders = self._folders(relative)
        if self.index is None or relative not in self.index and not any(
                f"{folder}/" in self.index for folder in folders[1:]):
            parts = relative.split("/")
            for depth in range(1, len(parts) + 1):
                prefix, is_folder = "/".join(parts[:depth]), depth < len(parts)
                if self._ignored(prefix, is_folder, folders[:depth]) or \
                        (self.git is None and is_folder and self._venv(prefix)):
                    return "ignored"
        if self._export_ignored(relative, folders):
            return "export-ignore"
        return None

