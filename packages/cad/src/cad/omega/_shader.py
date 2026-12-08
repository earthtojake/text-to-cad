"""A GSL model's field as the page draws it: the shader library omega's ``gsl`` writes of it, as the CAD Viewer's
``field`` route answers (``cad_server.viewer.fields``).

A field is shown by marching it, with no mesh. ``gsl eval``'s ``shader`` writes what a
page needs for that, in GLSL ES 3.00 for WebGL2: a library with no entry point that defines ``gsl_field(p)`` and
``gsl_march(...)`` (the first surface along a ray, as omega's own viewer marches), one uniform block carrying
time and the model's sliders, each with the byte it sits at, and the textures the field reads, as raw texels
written to a folder. ``payload`` asks for it and answers with it as plain data, each texture named by its file in
that folder and never by a path, each body by a short name (``cad.omega._mesh.body_names``), with the box the
page frames in place of the whole ``@scene`` box (``bounds``, and ``boundsFrom`` where it came from: ``_framed``),
and with each body's own look where the model gives one (``.color``, ``.material``): two functions of a point and a
body the library gains, named in ``entry`` (``_looks``).

Run as ``python -P -m cad.omega._shader MODEL OUT_DIR`` in the environment of ``cad[omega]``: the payload is one
line of JSON on stdout, a refusal gsl's words on stderr with exit status 2. ``--version`` in place of the two says
which ``gsl`` writes it (``version``).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

__all__ = ["BOUNDS_MEMORY", "BOUNDS_SECONDS", "LOOKS", "TARGET", "ShaderRefused", "main", "payload", "version"]

#: The language the page's renderer is written in: WebGL2's.
TARGET = "glsl-es300"


class ShaderRefused(RuntimeError):
    """``gsl`` wrote no shader of the model: its words (a model that does not compile, a field that reads a
    texture it cannot write), or that this ``gsl`` has no such question."""


def _asked(gsl: Path, model: Path, out_dir: Path) -> dict[str, Any]:
    """``gsl eval``'s ``shader`` of ``model``, its textures written into ``out_dir``. Raises
    ``omega_core.EvalError`` in gsl's words."""
    import omega_core

    from cad.omega._mesh import body_names

    with omega_core.Session(source_paths=(model.parent,), program=str(gsl)) as session:
        answer = dict(session.request({"op": "shader", "source": str(model), "target": TARGET,
                                       "outDir": str(out_dir)}))
        described = session.document(model).describe()
        returns = [str(body.get("name")) for body in answer.get("bodies") or ()]
        answer["bounds"], answer["boundsFrom"] = _framed(session, model, returns, answer.get("region"))
    names = {name for name in described.names if name != "return"}
    answer["bodies"] = [dict(body, name=name) for body, name in zip(answer.get("bodies") or (),
                                                                     body_names(returns, names))]
    return answer


#: What gsl's ``.box`` of a shape that fills all space reads: a box this far out bounds nothing.
UNBOUNDED = 1e5


def _framed(session: Any, model: Path, returns: list[str], region: Any) -> tuple[list[float] | None, str]:
    """The box the page frames, and where it came from, in gsl's own order: the returns' ``.box`` (declared with
    ``name.box = [lo, hi];`` or inferred by gsl, the box ``gsl compile`` meshes ahead of ``@scene``), unioned, where
    every one is bounded (``"box"``); else the box the evaluator finds the field fills (``bounds``, ``"evaluated"``),
    within the ``region`` marched and in the time and memory it is given (``_evaluated``); else none, and the page frames the ``@scene`` box (``"scene"``): a field that
    fills all of it, a gyroid, is framed by it."""
    import omega_core

    try:
        asked = session.request({"op": "eval", "source": str(model), "points": [[0, 0, 0]],
                                 "exprs": [f"({text}).box" for text in returns]})
        boxes = [[value[0] for value in group["values"]] for group in asked["groups"]]
    except (omega_core.EvalError, KeyError, IndexError, TypeError):
        boxes = []
    # A box with no extent on an axis is one gsl could not infer (a bare expression of a slider's value), not a part.
    if boxes and all(len(box) == 6 and all(abs(value) < UNBOUNDED for value in box)
                     and all(box[axis + 3] > box[axis] for axis in range(3)) for box in boxes):
        return [*(min(box[axis] for box in boxes) for axis in range(3)),
                *(max(box[axis] for box in boxes) for axis in range(3, 6))], "box"
    found = _evaluated(model, region)
    if found.get("found") and found.get("bboxMin") and found.get("bboxMax"):
        box = [*found["bboxMin"], *found["bboxMax"]]
        if region and len(region) == 6:
            box = [*(max(box[axis], region[axis]) for axis in range(3)),
                   *(min(box[axis], region[axis]) for axis in range(3, 6))]
            if box == [float(value) for value in region]:
                return None, "scene"
        return box, "evaluated"
    return None, "scene"


#: The longest the evaluator may take to find where a field is (s), and the most memory it may take (bytes) where the
#: system holds a process to it (Linux): its proof of a field whose intervals it cannot narrow (a hedgehog's noise
#: quills) can take gigabytes in seconds. Past either, the field is framed by its ``@scene`` box.
BOUNDS_SECONDS = 20.0
BOUNDS_MEMORY = 1 << 30


def _evaluated(model: Path, region: Any) -> dict[str, Any]:
    """gsl's ``bounds`` of ``model`` within ``region``, asked in a process of its own (``--bounds``) held to
    ``BOUNDS_SECONDS`` and ``BOUNDS_MEMORY`` and stopped with the gsl it started past them; ``{}`` where it
    answers nothing."""
    import os
    import signal
    import subprocess

    box = [str(float(value)) for value in region] if region and len(region) == 6 else []
    group = {"start_new_session": True} if os.name != "nt" else {}
    process = subprocess.Popen([sys.executable, "-P", "-m", "cad.omega._shader", "--bounds", str(model), *box],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                               **group)
    try:
        out, _ = process.communicate(timeout=BOUNDS_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL) if os.name != "nt" else process.kill()
        except OSError:
            pass
        process.communicate()
        return {}
    try:
        found = json.loads(out) if process.returncode == 0 else {}
    except ValueError:
        found = {}
    return found if isinstance(found, dict) else {}


def _bounds(model: Path, region: list[float]) -> dict[str, Any]:
    """``--bounds``: gsl's ``bounds`` of ``model`` (within ``region``, where given), this process and the gsl it starts
    held to ``BOUNDS_MEMORY`` where the system can. Raises ``omega_core.EvalError`` where gsl stops."""
    import omega_core

    from cad.omega._program import find_gsl

    try:
        import resource

        resource.setrlimit(resource.RLIMIT_DATA, (BOUNDS_MEMORY, resource.getrlimit(resource.RLIMIT_DATA)[1]))
    except (ImportError, AttributeError, ValueError, OSError):
        pass
    asked: dict[str, Any] = {"op": "bounds", "source": str(model)}
    if region:
        asked["region"] = region
    with omega_core.Session(source_paths=(model.parent,), program=str(find_gsl())) as session:
        return dict(session.request(asked))


def payload(model: Path, out_dir: Path) -> dict[str, Any]:
    """The field of ``model`` for the page: gsl's answer, its textures in ``out_dir`` and named by their files
    there. ``ShaderRefused`` where gsl writes none, saying why; ``cad.omega._program.OmegaMissingError`` where
    there is no gsl to ask."""
    import omega_core

    from cad.omega._program import find_gsl

    model, out_dir = Path(model).absolute(), Path(out_dir).absolute()
    gsl = find_gsl()
    try:
        answer = _asked(gsl, model, out_dir)
    except omega_core.EvalError as error:
        raise ShaderRefused(str(error)) from None
    textures = []
    for texture in answer.get("textures") or ():
        named = {key: value for key, value in texture.items() if key != "path"}
        named["file"] = Path(str(texture.get("path", ""))).name
        textures.append(named)
    looks, named = _looks(str(answer.get("code") or ""))
    if looks:
        answer["code"] = str(answer["code"]) + looks
        answer["entry"] = {**(answer.get("entry") or {}), **named}
    whole = _whole(model)
    answer["sliders"] = [dict(slider, integer=slider.get("name") in whole) for slider in answer.get("sliders") or ()]
    return {key: answer.get(key) for key in ("target", "code", "entry", "uniformBlock", "blockBytes", "uniforms",
                                             "sliders", "bodies", "region", "bounds", "boundsFrom")} | {"textures": textures,
                                                                                "timed": _timed(model)}


#: gsl's field as its library defines it: ``gsl_field(p)``, which reads the uniform block and hands ``sdShape`` the
#: point, the clock, then each slider and texture it takes.
_FIELD = re.compile(r"^gsl_shape gsl_field\(vec3 (\w+)\) \{\n(.*?)^\}", re.M | re.S)

#: The look gsl writes of the bodies, where the model gives one (its ``.color``, its ``.material``): gsl's function,
#: what it returns, the key in ``entry`` and the function the library gains for the page.
LOOKS = (("gsl_colorField", "vec4", "color", "cad_bodyColor"),
         ("gsl_materialField", "gsl_material", "material", "cad_bodyMaterial"))


def _looks(code: str) -> tuple[str, dict[str, str]]:
    """What the library gains so the page can ask a body's own look at a point, and the entry naming each.

    gsl writes a model's ``.color`` as ``gsl_colorField(p, time, body, ...)``, an sRGB colour and its alpha, 0 where
    the body has none; and its ``.material`` as ``gsl_materialField(p, time, body, ...)``, the record omega's own
    viewer shades by (surface: roughness, metallic, ior; emissive: sRGB and strength; volume: transmission,
    absorption distance, displacement; lay; ``present`` 0 where the body has none). Each takes, after the body, the
    sliders and textures ``gsl_field`` hands ``sdShape``, in that order. ``cad_bodyColor(p, body)`` and
    ``cad_bodyMaterial(p, body)`` read them from the uniform block as ``gsl_field`` does, so the page calls them as it
    calls ``gsl_field``. None where gsl wrote neither, or where its functions do not take what ``gsl_field`` gives."""
    field = _FIELD.search(code)
    if not field:
        return "", {}
    point, body = field.groups()
    call = re.search(rf"^\s*gsl_shape (\w+) = sdShape\(\s*{point}\s*,\s*(\w+)\s*((?:,\s*\w+\s*)*)\);\s*\n"
                     rf"\s*return \1;\s*\n", body, re.M)
    if not call:
        return "", {}
    head, time, rest = body[:call.start()], call.group(2), call.group(3)
    added, named = [], {}
    for asked, returns, key, ours in LOOKS:
        declared = re.search(rf"^{returns} {asked}\(([^)]*)\)", code, re.M)
        if not declared or declared.group(1).count(",") != rest.count(",") + 2:
            continue
        added.append(f"\n{returns} {ours}(vec3 {point}, uint cad_body) {{\n{head}"
                     f"    return {asked}({point}, {time}, cad_body{rest});\n}}\n")
        named[key] = ours
    return "".join(added), named


#: A slider as the model writes it: ``@range(lo, hi)`` and, on a line after it, ``name = value;``.
_SLIDER = r"@range\s*\(\s*([^,\s)]+)\s*,\s*([^,\s)]+)\s*\)\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^;\s]+)\s*;"


def _whole(model: Path) -> set[str]:
    """The sliders whose ends and value the model writes as whole numbers (``@range(6, 40)`` and ``teeth = 20;``,
    no point or exponent): a count, which the page steps by one. JSON's numbers cannot tell ``8.0`` from ``8``."""
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", model.read_text(encoding="utf-8", errors="replace"), flags=re.S)
    return {found.group(3) for found in re.finditer(_SLIDER, text)
            if all(re.fullmatch(r"[-+]?\d+", found.group(index)) for index in (1, 2, 4))}


def _timed(model: Path) -> bool:
    """Whether the model's own text reads ``time`` (outside a comment): what a page plays, where one that does
    not is a still. A file it imports is not read for it."""
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", model.read_text(encoding="utf-8", errors="replace"), flags=re.S)
    return re.search(r"\btime\b", text) is not None


def version() -> str:
    """What the ``gsl`` that writes the field says it is (``gsl 0.2.0``, at its path): a part of a kept field's key,
    so another ``gsl`` writes the field again. ``cad.omega._program.OmegaMissingError`` where there is none."""
    from cad._internal import programs
    from cad.omega._program import GSL, find_gsl

    found = find_gsl()
    return f"gsl {programs.version(GSL, found) or '?'} {found}"


def main(argv: list[str] | None = None) -> int:
    from cad.omega._program import OmegaMissingError

    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--version"]:
        try:
            sys.stdout.write(version() + "\n")
        except OmegaMissingError as error:
            print(str(error), file=sys.stderr)
            return 2
        return 0
    if args[:1] == ["--bounds"] and len(args) in (2, 8):
        import omega_core

        try:
            found = _bounds(Path(args[1]).absolute(), [float(value) for value in args[2:]])
        except (omega_core.EvalError, OmegaMissingError) as error:
            print(str(error), file=sys.stderr)
            return 2
        sys.stdout.write(json.dumps(found, separators=(",", ":")) + "\n")
        return 0
    if len(args) != 2:
        print("usage: python -m cad.omega._shader MODEL OUT_DIR | --version | --bounds MODEL [X0 Y0 Z0 X1 Y1 Z1]",
              file=sys.stderr)
        return 64
    try:
        found = payload(Path(args[0]), Path(args[1]))
    except (ShaderRefused, OmegaMissingError) as error:
        print(str(error), file=sys.stderr)
        return 2
    sys.stdout.write(json.dumps(found, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
