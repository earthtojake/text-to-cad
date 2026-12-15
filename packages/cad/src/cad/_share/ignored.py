"""What a project's own conventions keep out of what it shares, read as git reads them, with no git: a share's source
(``sharing.source_files``) is what made its model, less what these rules skip. Where they and git could disagree, they
are made to skip more (a folder's ``export-ignore`` skips it whole, every excludes file any configuration it reads names
is taken), and where a file of git's that decides them cannot be read they decide nothing (``Unreadable``): then no
source goes. One case can skip less: a system configuration this does not read (below).

- **In a git repository** (a folder at or over the file holds a ``.git``: a folder, or a file naming one, as a
  worktree's and a submodule's do): what ``git ls-files --cached --others --exclude-standard`` lists. A file the index
  holds goes whatever ignores it (``tracked``: the index read as git writes it, versions 2 to 4, SHA-1 or SHA-256
  objects, a sparse index's folders; a split index's shared part is not read, so a file only it holds is judged as one
  the index does not hold); any other is skipped where git skips it: the ``.gitignore`` of every folder from the
  repository's top down to it, ``$GIT_DIR/info/exclude``, ``$XDG_CONFIG_HOME/git/ignore`` and every
  ``core.excludesFile`` named by the configuration this reads -- the system's (``GIT_CONFIG_SYSTEM``, else
  ``/etc/gitconfig``), the person's (``GIT_CONFIG_GLOBAL``, else ``$XDG_CONFIG_HOME/git/config`` and
  ``~/.gitconfig``), the repository's and its worktree's, with the files they include (``include``, and every
  ``includeIf``, whatever its condition) --, each by git's rules (``Pattern``): the last pattern that matches decides,
  a deeper file's over a shallower's, a ``.gitignore``'s over ``info/exclude``'s over a global file's, and nothing in a
  folder that is skipped is taken back by a later ``!``. A system configuration git keeps elsewhere is not read: Git
  for Windows keeps its own beside the program, and a git built with another prefix under that prefix's ``etc``. Names
  are compared without their case where the repository's ``core.ignorecase`` says so, as git writes it on a file system
  that does (ASCII letters alone, as git compares them).
- **Not in one**: the ``.gitignore`` files from the project's folder down, by the same rules, over the defaults every
  template skips (``DEFAULTS``, in any case: virtual environments -- and any folder holding a ``pyvenv.cfg`` --,
  ``__pycache__``, ``node_modules``, ``.env``, editor and OS clutter).
- **Both**: a file whose ``export-ignore`` attribute is set -- by a global attributes file (``core.attributesFile``,
  else ``$XDG_CONFIG_HOME/git/attributes``), the ``.gitattributes`` from the top down, then
  ``$GIT_DIR/info/attributes``, a macro (``[attr]``) that sets it among them, a pattern in double quotes as git reads
  one -- on it or on a folder over it, as ``git archive`` leaves it out (a folder's whole); and a file inside another
  repository in the project (a folder below the top that holds a ``.git``: a submodule, a checkout inside it), whose
  files are that repository's, not the project's (``nested``).

Every file of git's is read as a regular file alone, never waiting on it (a pipe, a device or a folder in its place is
``Unreadable``), split on ``\\n`` alone and decoded as UTF-8, as git reads them. A pattern is matched as git matches it,
on the UTF-8 bytes of a name (``?`` is one byte, a class such as ``[[:alpha:]]`` ASCII alone), and without backtracking
(a set of positions in it per byte), so no name takes long whatever the pattern. Nothing else: no other ignore file
(``.dockerignore``, ``.npmignore``, ripgrep's ``.ignore``: each another tool's), and nothing looked for in a file's
contents.
"""

from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

__all__ = ["DEFAULTS", "Pattern", "Rules", "Unreadable", "tracked"]

#: What a project outside a git repository skips beside its ``.gitignore`` files: what every template skips.
DEFAULTS = (".git/", ".venv/", "venv/", "__pycache__/", "node_modules/", ".env", ".env.*", "*.pyc", ".DS_Store",
            "Thumbs.db", "desktop.ini", "*.swp", "*.swo", "*~", ".idea/", ".vscode/", ".mypy_cache/",
            ".pytest_cache/", ".ruff_cache/", ".tox/", ".ipynb_checkpoints/")

# The character classes a pattern names inside brackets (``[[:digit:]]``), as C's ``ctype`` tells them of a byte in
# git's locale: ASCII alone (a byte of a letter's UTF-8 past it is none of them).
_CLASSES = {
    "alnum": lambda c: c.isascii() and c.isalnum(), "alpha": lambda c: c.isascii() and c.isalpha(),
    "blank": lambda c: c in " \t", "cntrl": lambda c: ord(c) < 32 or c == "\x7f",
    "digit": lambda c: "0" <= c <= "9", "graph": lambda c: 33 <= ord(c) <= 126,
    "lower": lambda c: "a" <= c <= "z", "print": lambda c: 32 <= ord(c) <= 126,
    "punct": lambda c: 33 <= ord(c) <= 126 and not c.isalnum(), "space": lambda c: c in " \t\n\r\f\v",
    "upper": lambda c: "A" <= c <= "Z", "xdigit": lambda c: c in "0123456789abcdefABCDEF"}
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _bytewise(text: str) -> str:
    """``text`` as git matches it: its UTF-8 bytes, each one character (``?`` matches one byte, as git's does)."""
    return text.encode("utf-8", errors="surrogateescape").decode("latin-1")


class Unreadable(ValueError):
    """A file of git's that decides what a project skips, which cannot be read as git reads it: its path and why."""

    def __init__(self, path: Path | str, why: str) -> None:
        super().__init__(f"{path} cannot be read as git reads it ({why})")
        self.path, self.why = str(path), why


# --- patterns ----------------------------------------------------------------------------------------------------

def _compile(glob: str, fold: bool) -> list[tuple] | None:
    """A git wildmatch pattern (``WM_PATHNAME``) as steps: ``("char", c)``, ``("any",)`` (``?``: one character but a
    ``/``), ``("class", negated, items)``, ``("star",)`` (``*``: any characters but a ``/``), ``("all",)`` (a trailing
    ``/**``'s ``**``: anything), ``("dirs",)`` (``**/``: no folder, or any number of them). None for a pattern git
    matches nothing with: a bracket left open, a class of no name it knows."""
    steps: list[tuple] = []
    index, size = 0, len(glob)
    while index < size:
        character = glob[index]
        if character == "*":
            run = index
            while index < size and glob[index] == "*":
                index += 1
            double = index - run >= 2
            before = run == 0 or glob[run - 1] == "/"
            if double and before and index == size:
                steps.append(("all",))
                continue
            if double and before and glob[index] == "/":
                steps.append(("dirs",))
                index += 1
                continue
            steps.append(("star",))
            continue
        if character == "?":
            steps.append(("any",))
            index += 1
            continue
        if character == "[":
            found = _bracket(glob, index + 1, fold)
            if found is None:
                return None
            index, negated, items = found
            steps.append(("class", negated, items))
            continue
        if character == "\\":
            if index + 1 >= size:
                return None  # a pattern ending in a lone backslash matches nothing in git
            index += 1
            character = glob[index]
        steps.append(("char", character.translate(_ASCII_LOWER) if fold else character))
        index += 1
    return steps


def _bracket(glob: str, index: int, fold: bool) -> tuple[int, bool, list] | None:
    """A bracket expression from ``index`` (just past its ``[``): where it ends, whether it is negated (``!``, ``^``),
    and its items (a character, a range ``(low, high)``, or a class's test). None where it never closes."""
    size = len(glob)
    negated = index < size and glob[index] in "!^"
    if negated:
        index += 1
    items: list = []
    first = True
    while index < size:
        character = glob[index]
        if character == "]" and not first:
            return index + 1, negated, items
        first = False
        if character == "[" and glob.startswith("[:", index):
            end = glob.find(":]", index + 2)
            if end < 0:
                items.append("[")
                index += 1
                continue
            test = _CLASSES.get(glob[index + 2:end])
            if test is None:
                return None
            if fold and glob[index + 2:end] in ("upper", "lower"):
                test = _CLASSES["alpha"]
            items.append(test)
            index = end + 2
            continue
        if character == "\\":
            index += 1
            if index >= size:
                return None
            character = glob[index]
        if index + 2 < size and glob[index + 1] == "-" and glob[index + 2] != "]":
            high = glob[index + 2]
            if high == "\\":
                if index + 3 >= size:
                    return None
                high = glob[index + 3]
                index += 1
            items.append((character, high))
            index += 3
            continue
        items.append(character)
        index += 1
    return None


def _in_class(character: str, items: list, fold: bool) -> bool:
    for item in items:
        if callable(item):
            if item(character):
                return True
        elif isinstance(item, tuple):
            low, high = item
            if low <= character <= high or (fold and "a" <= character.lower() <= "z" and character.isascii() and (
                    low <= character.upper() <= high or low <= character.lower() <= high)):
                return True
        elif item == character or (fold and item.translate(_ASCII_LOWER) == character.translate(_ASCII_LOWER)):
            return True
    return False


def _matches(steps: list[tuple], text: str, fold: bool) -> bool:
    """Whether ``steps`` (``_compile``) match all of ``text``: every position in the pattern the text so far can
    reach, kept as a set, so the work is the text's length times the pattern's, whatever the pattern."""
    if fold:
        text = text.translate(_ASCII_LOWER)
    end = len(steps)

    def closure(states: set[tuple[int, bool]]) -> set[tuple[int, bool]]:
        found, todo = set(states), list(states)
        while todo:
            at, inside = todo.pop()
            if inside or at >= end:
                continue
            if steps[at][0] in ("star", "all", "dirs") and (at + 1, False) not in found:
                found.add((at + 1, False))
                todo.append((at + 1, False))
        return found

    states = closure({(0, False)})
    for character in text:
        following: set[tuple[int, bool]] = set()
        for at, inside in states:
            if at >= end:
                continue
            step = steps[at]
            kind = step[0]
            if kind == "dirs":  # (?:.*/)?: inside it, any characters until a / leaves it
                following.add((at, True))
                if character == "/":
                    following.add((at + 1, False))
            elif inside:
                continue
            elif kind == "char":
                if step[1] == character:
                    following.add((at + 1, False))
            elif kind == "any":
                if character != "/":
                    following.add((at + 1, False))
            elif kind == "class":
                if character != "/" and _in_class(character, step[2], fold) != step[1]:
                    following.add((at + 1, False))
            elif kind == "star":
                if character != "/":
                    following.add((at, False))
            elif kind == "all":
                following.add((at, False))
        states = closure(following)
        if not states:
            return False
    return (end, False) in states


@dataclass(frozen=True)
class Pattern:
    """One line of an ignore file (or an attributes file's pattern), as git reads it: matched against a path relative
    to ``base`` (the folder of the file it is in, ``/`` separated, ``""`` its top); a pattern with no ``/`` but a
    trailing one matches a name at any depth, one with a ``/`` the path from ``base``; ``negated`` (a leading ``!``),
    ``folder`` (a trailing ``/``: a folder alone), ``fold`` (names compared without their case)."""

    base: str
    steps: tuple | None
    negated: bool
    folder: bool
    anywhere: bool
    fold: bool = False

    @classmethod
    def parse(cls, line: str, base: str, *, negation: bool = True, fold: bool = False) -> Pattern | None:
        """The pattern of ``line``, or None for a blank line, a comment, or what git takes for none."""
        line = line.rstrip("\r")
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
        folder = line.endswith("/")
        if folder:
            line = line.rstrip("/")
        if not line:
            return None
        anywhere = "/" not in line
        line = line.lstrip("/")
        steps = _compile(_bytewise(line), fold)
        return cls(base, tuple(steps) if steps is not None else None, negated, folder, anywhere, fold)

    def matches(self, path: str, is_folder: bool) -> bool:
        """Whether it matches ``path`` (``/`` separated, from the repository's or the project's top)."""
        if self.steps is None or (self.folder and not is_folder):
            return False
        if self.base:
            prefix = self.base + "/"
            if not (path.translate(_ASCII_LOWER).startswith(prefix.translate(_ASCII_LOWER)) if self.fold
                    else path.startswith(prefix)):
                return False
            path = path[len(prefix):]
        target = path.rsplit("/", 1)[-1] if self.anywhere else path
        return _matches(list(self.steps), _bytewise(target), self.fold)


# --- git's files -------------------------------------------------------------------------------------------------


def _bytes(path: Path) -> bytes | None:
    """The bytes of a file of git's, read as a regular file alone and never waiting (``O_NONBLOCK``: a pipe opens at
    once, and is refused); None where it is not there. ``Unreadable`` for anything else there -- a folder, a pipe, a
    device, a socket -- or a file that cannot be read."""
    import stat

    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        descriptor = os.open(path, flags)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except IsADirectoryError:
        raise Unreadable(path, "a folder where a file is read") from None
    except OSError as error:
        raise Unreadable(path, error.strerror or str(error)) from None
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise Unreadable(path, "no regular file: a folder, a pipe, a device or a socket")
        if getattr(os, "O_NONBLOCK", 0) and hasattr(os, "set_blocking"):
            os.set_blocking(descriptor, True)
        chunks = []
        while chunk := os.read(descriptor, 1 << 20):
            chunks.append(chunk)
        return b"".join(chunks)
    except OSError as error:
        raise Unreadable(path, error.strerror or str(error)) from None
    finally:
        os.close(descriptor)


def _lines(path: Path) -> list[str]:
    """The lines of a file of git's, split on ``\\n`` alone as git splits them, its text UTF-8; none where it is not
    there. ``Unreadable`` where it is there and cannot be read as a regular file (``_bytes``), or is no UTF-8."""
    data = _bytes(path)
    if data is None:
        return []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Unreadable(path, "not UTF-8") from None
    return text.split("\n")


def _repository(at: Path) -> tuple[Path, Path] | None:
    """The git repository ``at`` lies in: its top (the folder that holds its ``.git``) and its git folder (the
    ``.git`` folder, or the one a ``.git`` file names: a worktree's, a submodule's); None outside one. ``Unreadable``
    for a ``.git`` file that names no folder there."""
    for folder in (at, *at.parents):
        marker = folder / ".git"
        if marker.is_dir():
            return folder, marker
        if os.path.lexists(marker) and not marker.is_file():
            raise Unreadable(marker, "neither a folder nor a file")
        if marker.is_file():
            text = "".join(_lines(marker)).strip()
            if not text.startswith("gitdir:"):
                raise Unreadable(marker, "no gitdir: line")
            named = Path(text[len("gitdir:"):].strip())
            git = (named if named.is_absolute() else (folder / named)).resolve()
            if not git.is_dir():
                raise Unreadable(marker, f"it names {git}, which is no folder")
            return folder, git
    return None


def _common(git: Path) -> Path:
    """A worktree's git folder's shared one (its ``commondir``), where the configuration and ``info`` are."""
    told = "".join(_lines(git / "commondir")).strip()
    return (git / told).resolve() if told else git


_SECTION = re.compile(r'\[\s*([A-Za-z0-9.-]+)(?:\s+"((?:[^"\\]|\\.)*)")?\s*\]')
_KEY = re.compile(r"[A-Za-z][A-Za-z0-9-]*")


def _config(path: Path, found: dict[str, list[str]] | None = None, depth: int = 0) -> dict[str, list[str]]:
    """Every value a git configuration file sets, by ``section.key`` (lower case, a subsection's ``section.sub.key``),
    each in the order it is set, with the files it includes read where they are named (``include.path``, and every
    ``includeIf``'s whatever its condition: what is read is more, never less, than git reads). ``Unreadable`` for a
    line git would refuse."""
    found = {} if found is None else found
    if depth > 10:
        raise Unreadable(path, "includes nested more than 10 deep")
    section = ""
    lines = _lines(path)
    index = 0
    while index < len(lines):
        line = lines[index].rstrip("\r")
        while line.endswith("\\") and index + 1 < len(lines):  # a value continued on the next line
            index += 1
            line = line[:-1] + lines[index].rstrip("\r")
        index += 1
        stripped = line.strip()
        if not stripped or stripped[0] in "#;":
            continue
        if stripped.startswith("["):
            match = _SECTION.match(stripped)
            if match is None:
                raise Unreadable(path, f"line {index}: {stripped[:40]!r} is no section")
            section = match.group(1).lower() + (f".{match.group(2)}" if match.group(2) is not None else "")
            stripped = stripped[match.end():].strip()  # git takes a value on the section's own line
            if not stripped or stripped[0] in "#;":
                continue
        if not section:
            raise Unreadable(path, f"line {index}: a value outside any section")
        key, equals, value = stripped.partition("=")
        key = key.strip()
        if _KEY.fullmatch(key) is None:
            raise Unreadable(path, f"line {index}: {key[:40]!r} is no key")
        value = value.strip() if equals else "true"
        if value.startswith('"') and value.endswith('"') and len(value) > 1:
            value = value[1:-1]
        else:
            value = re.split(r"\s[#;]", value)[0].strip()
        name = f"{section}.{key.lower()}"
        found.setdefault(name, []).append(value)
        if section == "include" or section.startswith("includeif."):
            if key.lower() == "path" and value:
                included = Path(os.path.expanduser(value))
                _config(included if included.is_absolute() else path.parent / included, found, depth + 1)
    return found


def _global_configs() -> list[Path]:
    """The configuration files over a repository's own that this reads: the system's (``GIT_CONFIG_SYSTEM``, else
    ``/etc/gitconfig``, read even where ``GIT_CONFIG_NOSYSTEM`` says git reads none: more, never less) and the
    person's (``GIT_CONFIG_GLOBAL``, else ``$XDG_CONFIG_HOME/git/config`` and ``~/.gitconfig``). Not a system
    configuration kept elsewhere: Git for Windows keeps its own beside the program, and a git built with another
    prefix under that prefix's ``etc``, which this does not know."""
    home = Path(os.path.expanduser("~"))
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    system = os.environ.get("GIT_CONFIG_SYSTEM") or ("/etc/gitconfig" if os.name != "nt" else "")
    given = os.environ.get("GIT_CONFIG_GLOBAL")
    return [*([Path(system)] if system else []), *([Path(given)] if given else [xdg / "git" / "config",
                                                                              home / ".gitconfig"])]


def _true(values: list[str]) -> bool:
    return any(value.lower() in ("true", "yes", "on", "1") for value in values)


def tracked(top: Path, git: Path, *, fold: bool = False) -> set[str] | None:
    """The paths the repository's index holds (``/`` separated, from its top; folded to lower case where ``fold``), a
    sparse index's folders as their path and a ``/``; None where it holds none (no index yet). ``Unreadable`` for an
    index that is not one git writes, or that ends before its entries do."""
    path = git / "index"
    data = _bytes(path)
    if data is None:
        return None
    if len(data) < 12 or data[:4] != b"DIRC":
        raise Unreadable(path, "no index git writes")
    version, count = struct.unpack(">II", data[4:12])
    if version not in (2, 3, 4):
        raise Unreadable(path, f"an index of version {version}")
    config = {**_config(_common(git) / "config"), **_config(git / "config.worktree")}
    hashed = 32 if any(value.lower() == "sha256" for value in config.get("extensions.objectformat", [])) else 20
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
                if strip > len(previous):
                    raise ValueError("strips more than the name before it")
                name = previous[:len(previous) - strip] + data[at:end]
                at = end + 1
            else:
                end = data.index(b"\0", at)
                name = data[at:end]
                at = start + ((end - start + 8) & ~7)
            previous = name
            text = name.decode("utf-8", errors="surrogateescape")
            found.add(text.translate(_ASCII_LOWER) if fold else text)
    except (IndexError, ValueError, struct.error):
        raise Unreadable(path, "it ends before its entries do") from None
    return found


def _attribute_fields(line: str) -> list[str]:
    """An attributes line as git splits it: its pattern first -- in double quotes, as C quotes a string (``\\"``,
    ``\\\\``, ``\\t``, ``\\n``, an octal ``\\ooo``: a pattern with a space in it), else up to the first
    whitespace -- then each attribute, split on whitespace."""
    if not line.startswith('"'):
        return line.split()
    index, pattern = 1, bytearray()
    escapes = {"a": 7, "b": 8, "f": 12, "n": 10, "r": 13, "t": 9, "v": 11, "\\": 92, '"': 34}
    while index < len(line) and line[index] != '"':
        character = line[index]
        if character == "\\" and index + 1 < len(line):
            following = line[index + 1]
            if following in escapes:
                pattern.append(escapes[following])
                index += 2
                continue
            if following in "0123" and re.fullmatch(r"[0-7]{3}", line[index + 1:index + 4]):
                pattern.append(int(line[index + 1:index + 4], 8))
                index += 4
                continue
        pattern += character.encode("utf-8")
        index += 1
    if index >= len(line):
        return line.split()  # no closing quote: git takes the line as it is
    return [pattern.decode("utf-8", errors="surrogateescape"), *line[index + 1:].split()]


# --- the rules ---------------------------------------------------------------------------------------------------


class Rules:
    """What a project at ``root`` shares of its files, by the rules of the module: ``skipped(path)`` says why a file
    there (absolute) is left out, or None. ``Unreadable`` (here, or from ``skipped`` as it reads a folder's files)
    where a file of git's that decides it cannot be read."""

    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(os.path.abspath(root))
        found = _repository(self.root)
        self.top, self.git = found if found is not None else (self.root, None)
        self._ignores: dict[str, list[Pattern]] = {}
        self._attributes: dict[str, list[tuple[Pattern, bool | None]]] = {}
        self._venvs: dict[str, bool] = {}
        self._nested: dict[str, bool] = {}
        self.macros: dict[str, list[str]] = {}
        self.outer: list[Pattern] = []  # the global files', then info/exclude's: below every .gitignore
        self.first: list[tuple[Pattern, bool | None]] = []  # the global attributes file's: below every .gitattributes
        self.last: list[tuple[Pattern, bool | None]] = []  # info/attributes': over every .gitattributes
        self.fold = False
        self.index: set[str] | None = None
        home = Path(os.path.expanduser("~"))
        xdg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        if self.git is not None:
            settings: dict[str, list[str]] = {}
            for config in _global_configs():
                _config(config, settings)
            common = _common(self.git)
            _config(common / "config", settings)
            _config(self.git / "config.worktree", settings)
            self.fold = _true(settings.get("core.ignorecase", []))
            self.index = tracked(self.top, self.git, fold=self.fold)
            # Every excludes file any configuration names, and the default one beside them: more, never less.
            excludes = [Path(os.path.expanduser(value)) for value in settings.get("core.excludesfile", []) if value]
            for source in (*dict.fromkeys([*excludes, xdg / "git" / "ignore"]), common / "info" / "exclude"):
                source = source if source.is_absolute() else self.top / source
                self.outer += [pattern for line in _lines(source)
                               if (pattern := Pattern.parse(line, "", fold=self.fold)) is not None]
            attributes = [Path(os.path.expanduser(value)) for value in settings.get("core.attributesfile", []) if value]
            for source in dict.fromkeys([*attributes, xdg / "git" / "attributes"]):
                self.first += self._attributes_of(source if source.is_absolute() else self.top / source, "",
                                                  macros=True)
            self._attribute_file("")  # its macros, before info/attributes' patterns use them
            self.last = self._attributes_of(common / "info" / "attributes", "", macros=True)
        else:
            # Every template's names, in any case on every system: more, never less.
            self.outer = [pattern for line in DEFAULTS if (pattern := Pattern.parse(line, "", fold=True)) is not None]

    def _relative(self, path: str | os.PathLike[str]) -> str:
        return Path(os.path.relpath(os.path.abspath(path), self.top)).as_posix()

    def _ignore_file(self, folder: str) -> list[Pattern]:
        if folder not in self._ignores:
            self._ignores[folder] = [pattern for line in _lines(self.top / folder / ".gitignore")
                                     if (pattern := Pattern.parse(line, folder, fold=self.fold)) is not None]
        return self._ignores[folder]

    def _attributes_of(self, path: Path, base: str, *, macros: bool = False) -> list[tuple[Pattern, bool | None]]:
        """The ``export-ignore`` values an attributes file sets, each with its pattern: ``True`` set, ``False`` unset
        (``-``), ``None`` unspecified (``!``); a macro (``[attr]``) that sets it among them, where the file is one git
        takes macros from (``macros``: the top's, ``info/attributes``, the global one)."""
        found = []
        for line in _lines(path):
            fields = _attribute_fields(line.strip())
            if not fields or fields[0].startswith("#"):
                continue
            if fields[0].startswith("[attr]"):
                if macros:
                    self.macros[fields[0][len("[attr]"):]] = fields[1:]
                continue
            pattern = Pattern.parse(fields[0], base, negation=False, fold=self.fold)
            if pattern is None:
                continue
            for value in self._values(fields[1:], 0):
                found.append((pattern, value))
        return found

    def _values(self, fields: list[str], depth: int) -> list[bool | None]:
        values: list[bool | None] = []
        for field in fields:
            if field in ("export-ignore", "-export-ignore", "!export-ignore"):
                values.append(True if field == "export-ignore" else False if field[0] == "-" else None)
            elif field in self.macros and depth < 8:  # a macro set: what it sets, export-ignore among them
                values += self._values(self.macros[field], depth + 1)
        return values

    def _attribute_file(self, folder: str) -> list[tuple[Pattern, bool | None]]:
        if folder not in self._attributes:
            self._attributes[folder] = self._attributes_of(self.top / folder / ".gitattributes", folder,
                                                           macros=folder == "")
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

    def _another(self, folder: str) -> bool:
        """Whether ``folder`` (below the top) is another repository's: it holds a ``.git``."""
        if folder not in self._nested:
            self._nested[folder] = os.path.lexists(self.top / folder / ".git")
        return self._nested[folder]

    def _export_ignored(self, relative: str, folders: list[str]) -> bool:
        parts = relative.split("/")
        for depth in range(1, len(parts) + 1):
            path, is_folder = "/".join(parts[:depth]), depth < len(parts)
            decided: bool | None = None
            for pattern, value in [*self.first,
                                   *(found for folder in folders[:depth] for found in self._attribute_file(folder)),
                                   *self.last]:
                if pattern.matches(path, is_folder):
                    decided = value
            if decided:
                return True
        return False

    def _held(self, relative: str, folders: list[str]) -> bool:
        if self.index is None:
            return False
        key = relative.translate(_ASCII_LOWER) if self.fold else relative
        return key in self.index or any(f"{folder.translate(_ASCII_LOWER) if self.fold else folder}/" in self.index
                                        for folder in folders[1:])

    def skipped(self, path: str | os.PathLike[str]) -> str | None:
        """Why the project skips the file at ``path`` (absolute, under its top), in a few words, or None where it
        shares it: ``outside`` its top, ``nested`` in another repository below it, ``ignored`` by git's rules (or,
        outside a repository, by its ``.gitignore`` files and the defaults), or ``export-ignore``."""
        relative = self._relative(path)
        if relative == ".." or relative.startswith("../"):
            return "outside"
        folders = self._folders(relative)
        if any(self._another(folder) for folder in folders[1:]):
            return "nested"
        if not self._held(relative, folders):
            parts = relative.split("/")
            for depth in range(1, len(parts) + 1):
                prefix, is_folder = "/".join(parts[:depth]), depth < len(parts)
                if self._ignored(prefix, is_folder, folders[:depth]) or \
                        (self.git is None and is_folder and self._venv(prefix)):
                    return "ignored"
        if self._export_ignored(relative, folders):
            return "export-ignore"
        return None
