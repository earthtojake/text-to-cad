"""A GSL model's sliders written back into its file: ``POST /api/v1/documents/gsl/<id>/parameters``.

A slider is how gsl reads one: a top-level assignment of a number literal, ``name = 8.0;``, that a
``@range(min, max)`` annotation stands before (on the line before it, or on the same line; other annotations,
blank lines and comments may stand between them). gsl takes the literal as the slider's value and refuses a file
whose value is outside its range, ends included. An assignment of anything but a literal (``r = 4.0 * 2.0;``) is
no slider, to gsl or here.

The page shows the field gsl wrote of the file, moves a slider by writing its uniform (no request), and saves
the values it holds here: ``{"values": {name: number, ...}, "expected": "<sha256 of the file the page shows>"}``,
its catalog row's ``hash``. Only the number literal of each named slider's assignment is rewritten; every other
byte stays as it was. The file is written whole or not at all (a temporary file in its folder, then an atomic
replace), and a change is refused, the file left as it was:

* 409 ``file_changed`` where the file's bytes are not the ones the page read (``expected``): the page reads the
  new ones and the person saves on them;
* 400 ``unknown_parameter`` for a name that is no slider of the file, ``not_a_number`` for a value that is not a
  finite number, ``out_of_range`` for one outside the slider's range (gsl would refuse the file), and
  ``not_writable`` for a file that is not UTF-8 text.

A whole-number slider (its ``@range``'s ends and its value written as whole numbers, ``@range(6, 40)`` and ``teeth
= 20;``: a count) is written as one where the value sent is whole (``21``); any other value as a number with a point
(``9.0``, ``2.5``), as gsl reads every value.

Answered 200 ``{"revision", "written": [{"name", "from", "to", "file"}]}``: the file's sha256 now (its catalog
row's ``hash`` from now on) and each value changed, ``file`` its name; a value the file already holds is not
written, and a request that changes nothing writes nothing.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

__all__ = ["FieldParameterRefused", "Slider", "sliders", "write_parameters"]

# GSL's tokens, as far as a slider needs them: comments and blanks are skipped, a number is one token, an
# annotation's ``@`` is its own, and everything else is one character.
_TOKEN = re.compile(r"""
    (?P<space>\s+)
  | (?P<comment>//[^\n]*|/\*.*?\*/)
  | (?P<number>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<string>"(?:[^"\\\n]|\\.)*")
  | (?P<other>.)
""", re.VERBOSE | re.DOTALL)
_OPEN, _CLOSE = "({[", ")}]"
# Most decimals a value is written with: the page's own rounding of what it sends.
_DECIMALS = 6
# One write of a file at a time in this process: a second Save waits for the first, then reads what it wrote.
_WRITING = threading.Lock()


@dataclass(frozen=True)
class Slider:
    """One slider of a file: its name, range and value, where its literal is (``start``, ``end``: characters
    of the text, a leading ``-`` included), and whether it counts (``integer``: its range's ends and its value are
    all written as whole numbers, with no point and no exponent)."""

    name: str
    minimum: float
    maximum: float
    value: float
    start: int
    end: int
    integer: bool = False


class FieldParameterRefused(ValueError):
    """A change of a file's sliders refused: its ``code``, its status, what is wrong and what to do."""

    def __init__(self, status: int, code: str, error: str, hint: str) -> None:
        super().__init__(error)
        self.status, self.code, self.hint = status, code, hint


def _tokens(text: str) -> list[tuple[str, str, int, int, int]]:
    """``(kind, text, start, end, depth)`` of each token but blanks and comments; ``depth`` is how many brackets
    are open where it stands (0: the file's top level)."""
    found = []
    depth = 0
    for match in _TOKEN.finditer(text):
        kind = match.lastgroup or "other"
        if kind in ("space", "comment"):
            continue
        token = match.group()
        if token in _CLOSE:
            depth = max(depth - 1, 0)
        found.append((kind, token, match.start(), match.end(), depth))
        if token in _OPEN:
            depth += 1
    return found


def _signed(tokens, at: int) -> tuple[float, int, int, int, bool] | None:
    """The number at ``tokens[at]`` (a ``-`` before it taken), as ``(value, start, end, next index, whole)``;
    ``whole``: written as a whole number, with no point and no exponent."""
    negative = at < len(tokens) and tokens[at][1] == "-"
    first = at + 1 if negative else at
    if first >= len(tokens) or tokens[first][0] != "number":
        return None
    literal = tokens[first][1]
    value = float(literal)
    return (-value if negative else value), tokens[at][2], tokens[first][3], first + 1, literal.isdigit()


def sliders(text: str) -> list[Slider]:
    """The sliders of a file's text, in their order (see the module); the first of a name where it is twice."""
    tokens = _tokens(text)
    found: dict[str, Slider] = {}
    at = 0
    ranged: tuple[float, float, bool] | None = None
    while at < len(tokens):
        kind, token, _start, _end, depth = tokens[at]
        if depth:
            ranged = None
            at += 1
            continue
        # An annotation: `@name` and its arguments, which a `@range` reads.
        if token == "@" and at + 1 < len(tokens) and tokens[at + 1][0] == "name":
            label = tokens[at + 1][1]
            at += 2
            if at < len(tokens) and tokens[at][1] == "(":
                low = _signed(tokens, at + 1)
                high = _signed(tokens, low[3] + 1) if low and low[3] < len(tokens) and tokens[low[3]][1] == "," else None
                closes = high is not None and high[3] < len(tokens) and tokens[high[3]][1] == ")"
                if label == "range":
                    ranged = (low[0], high[0], low[4] and high[4]) if closes else None
                while at < len(tokens) and not (tokens[at][1] == ")" and tokens[at][4] == 0):
                    at += 1
                at += 1
            continue
        # A statement: an annotated `name = <number>;` is a slider; anything else lets the annotation go.
        if kind == "name" and ranged and at + 1 < len(tokens) and tokens[at + 1][1] == "=":
            number = _signed(tokens, at + 2)
            if number and number[3] < len(tokens) and tokens[number[3]][1] == ";" and token not in found:
                found[token] = Slider(token, ranged[0], ranged[1], number[0], number[1], number[2], ranged[2] and number[4])
        # The statement ends at its `;`, or a declaration at the `}` that closes its body.
        ranged = None
        while at < len(tokens) and not (tokens[at][1] in ";}" and tokens[at][4] == 0):
            at += 1
        at += 1
    return list(found.values())


def _written(value: float, integer: bool = False) -> str:
    """A value as gsl reads it back: at most six decimals, always with a point (``9.0``, ``2.5``, ``-0.125``); a
    whole value of a whole-number slider (``integer``) as a whole number (``21``)."""
    if integer and value == int(value):
        return str(int(value))
    text = f"{value:.{_DECIMALS}f}".rstrip("0")
    text = text + "0" if text.endswith(".") else text
    return "0.0" if text in ("-0.0", "") else text


def _number(value) -> float | None:
    """``value`` as a finite number, or None: a bool is not one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def write_parameters(path: str | os.PathLike, values: dict, expected: str) -> dict:
    """Write ``values`` (``{name: number}``) into the sliders of the ``.gsl`` at ``path``, where its bytes are
    still the ones whose sha256 is ``expected`` (see the module for the answer and the refusals)."""
    from cad._internal.atomic_replace import write_bytes_atomic

    model = Path(path)
    with _WRITING:
        data = model.read_bytes()
        revision = hashlib.sha256(data).hexdigest()
        if revision != expected:
            raise FieldParameterRefused(409, "file_changed", f"{model.name} changed since the page read it",
                                        "the viewer reads it again: set the values on what it shows now, then save")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise FieldParameterRefused(400, "not_writable", f"{model.name} is not UTF-8 text",
                                        "save the file as UTF-8, then set its sliders") from None
        declared = {slider.name: slider for slider in sliders(text)}
        changes: list[tuple[Slider, float]] = []
        for name, given in values.items():
            slider = declared.get(name)
            if slider is None:
                raise FieldParameterRefused(400, "unknown_parameter", f"{model.name} has no slider {name!r}",
                                            "a slider is a top-level `name = <number>;` after `@range(min, max)`"
                                            + (f"; its sliders are {', '.join(declared)}" if declared else ""))
            number = _number(given)
            if number is None:
                raise FieldParameterRefused(400, "not_a_number", f"{name} takes a finite number, not {given!r}",
                                            "send a number")
            number = float(_written(number))
            if not slider.minimum <= number <= slider.maximum:
                raise FieldParameterRefused(400, "out_of_range",
                                            f"{name} = {_written(number)} is outside its range [{slider.minimum:g}, {slider.maximum:g}]",
                                            "send a value inside the slider's @range, ends included")
            if number != slider.value:
                changes.append((slider, number))
        if not changes:
            return {"revision": revision, "written": []}
        edited = text
        # From the end of the file back, so each literal's place stands as it was read.
        for slider, number in sorted(changes, key=lambda change: change[0].start, reverse=True):
            edited = edited[:slider.start] + _written(number, slider.integer) + edited[slider.end:]
        payload = edited.encode("utf-8")
        write_bytes_atomic(model, payload)
    written = [{"name": slider.name, "from": slider.value, "to": number, "file": model.name}
               for slider, number in sorted(changes, key=lambda change: change[0].start)]
    return {"revision": hashlib.sha256(payload).hexdigest(), "written": written}
