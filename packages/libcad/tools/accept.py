"""The acceptance parity: what cad's engine opens, the core opens, the same.

    python tools/accept.py --library LIBRARY [--variants N] [--jobs J] [--seconds S] [--list PATHS] [--cache DIR]
                           [--refuse FILE]... FILE...

What a viewer draws of a document is what the core makes of it, so a file the engine opens and the core refuses is a
regression. Each file
(and, with --variants, N deterministic one-character variants of each STEP -- a comma dropped or doubled, a digit
changed -- and of each .xbf one with bytes after its tree, written in a temporary folder) is read by the engine (bench/reference.py's read: an .xbf as
document.Loaded, a STEP as the engine served it in Python; each part measured from its shape bytes, bench/facts.py), each in a process of its own
under ENGINE_SECONDS, and by the core's native build (LIBRARY: tools/native.sh's, or scripts/library.sh's), each in a
process of its own too (``--core-one``). Per file:
  - the engine opens it and every part's box is finite and within SANE mm ("sane"): the core must open it with the
    same parts, names and keys, each part's box within POINT of the engine's (relative to its size, at least POINT)
    and its volume within VOLUME of it;
  - otherwise (the engine refuses it, hangs past its time (ENGINE_SECONDS, or --seconds, the core's too), crashes, or serves a part past SANE): the core refusing,
    trapping or stopping agrees, and so does its opening it into the same; its opening it sane is counted apart
    ("the core opens what the engine does not"), not failed, and so is a part the engine's read leaves empty (no box,
    no volume) that the core's holds whole.
And each --refuse FILE, a document cad wrote in another format than the one it reads: the engine and the core must
both refuse it, in the same words (``document.unsupported``'s, after the file's name: "... was written in xbf/8 by
cadgen 0.8.0, and this cad reads xbf/10 alone: ..."), "refused alike".
One line per file, then a table; the exit status is 1 where the core refused, or answered otherwise than the engine,
a file the engine opens sane, or where a --refuse file is not refused alike. Standard library only (the engine's read runs in cad's environment, as this does).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
# A box's corner within POINT of its size (at least POINT mm), a volume within VOLUME of itself: the two builds' C
# maths libraries move a STEP's geometry a last bit (README.md, "A STEP"), which moves a box by 1e-7 mm at most.
POINT, VOLUME = 1e-6, 1e-6
# The largest coordinate a part may reach (src/occt/document.cpp's SANE): past it the engine's answer is garbage.
SANE = 1e9
ENGINE_SECONDS = 120


def engine_one(path: Path, cache: Path | None = None) -> dict:
    """The engine's read of one file (this process). With ``cache``, a part's measure is kept there by its key (its
    geometry's digest, so the same geometry anywhere) and read back."""
    sys.path.insert(0, str(HERE.parent / "bench"))
    import reference
    from facts import Topology  # the engine's facts as its Python measured them, the reference (bench/facts.py)
    from cad._engine.document import Loaded
    from cad._engine.mesh import shape_bytes

    if path.suffix.lower() in (".step", ".stp"):
        found, parts = reference.step_read(path)
    else:
        loaded = Loaded(path)
        found = reference.served(loaded, path)
        blobs: dict[str, bytes] = {}
        for p in loaded.prototypes:
            blobs.setdefault(p.key, shape_bytes(p.shape))
        parts = [(p.index, p.key, blobs[p.key]) for p in loaded.prototypes]
    measures = []
    for _, key, data in parts:
        kept = cache / f"measure-{key}.json" if cache else None
        if kept and kept.exists():
            measures.append(json.loads(kept.read_text()))
            continue
        measured = Topology(data).measured()
        measures.append({"box": measured.get("box"), "volume": measured.get("volume")})
        if kept:
            kept.write_text(json.dumps(measures[-1]))
    prototypes = found["prototypes"]
    return {"outcome": "ok", "parts": len(prototypes), "names": [p.get("name") for p in prototypes],
            "keys": [p.get("key") for p in prototypes], "measures": measures}


def engine(path: Path, seconds: float = ENGINE_SECONDS, cache: Path | None = None) -> dict:
    """The engine's read of one file, in a process of its own: a hang or a crash is its outcome too. With ``cache``,
    the answer is kept there by the file's digest and read back."""
    kept = cache / f"file-{hashlib.sha256(path.read_bytes()).hexdigest()}.json" if cache else None
    if kept and kept.exists():
        return json.loads(kept.read_text())
    try:
        done = subprocess.run([sys.executable, __file__, "--engine-one", str(path), *([str(cache)] if cache else [])],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=seconds)
        lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
        row = (json.loads(lines[-1]) if done.returncode == 0 and lines else
               {"outcome": "crashed", "error": f"exit {done.returncode}: {done.stderr.strip()[-200:]}"})
    except subprocess.TimeoutExpired:
        row = {"outcome": "hang", "error": f"past {seconds} s"}
    if kept and row["outcome"] != "crashed":  # a crash may be the machine's (memory), not the file's: asked again
        kept.write_text(json.dumps(row))
    return row


def core_one(library: Path, path: Path) -> dict:
    """The core's read of one file (this process), by the native build ``library``: its structure, and every part
    measured as a whole."""
    import ctypes

    lib = ctypes.CDLL(str(library))
    u32p = ctypes.POINTER(ctypes.c_uint32)
    for name in ("cad_open_step", "cad_open_xbf"):
        getattr(lib, name).argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32]
    lib.cad_structure.argtypes = [ctypes.c_int32, u32p]
    lib.cad_measure.argtypes = [ctypes.c_int32, ctypes.c_int32, u32p]
    lib.cad_structure.restype = lib.cad_measure.restype = ctypes.c_void_p
    lib.cad_last_error.restype = ctypes.c_char_p
    lib.cad_free.argtypes = [ctypes.c_void_p]

    def answer(at, size) -> bytes:
        if not at:
            raise RuntimeError((lib.cad_last_error() or b"").decode("utf-8", "replace"))
        try:
            return ctypes.string_at(at, size.value)
        finally:
            lib.cad_free(at)

    data = path.read_bytes()
    kind = "step" if path.suffix.lower() in (".step", ".stp") else "xbf"
    doc = getattr(lib, f"cad_open_{kind}")(data, len(data), b"", 0)
    if not doc:
        return {"outcome": "refused", "error": (lib.cad_last_error() or b"").decode("utf-8", "replace")[:300]}
    try:
        size = ctypes.c_uint32()
        structure = json.loads(answer(lib.cad_structure(doc, ctypes.byref(size)), size))
        prototypes = structure["prototypes"]
        measures = []
        for part in range(len(prototypes)):
            measured = json.loads(answer(lib.cad_measure(doc, part, ctypes.byref(size)), size))
            measures.append({"box": measured.get("box"), "volume": measured.get("volume")})
    except RuntimeError as error:
        return {"outcome": "refused", "error": str(error).split("\n")[0][:300]}
    return {"outcome": "ok", "parts": len(prototypes), "names": [p.get("name") for p in prototypes],
            "keys": [p.get("key") for p in prototypes], "measures": measures}


def core_read(library: Path, path: Path, seconds: float = ENGINE_SECONDS) -> dict:
    """The core's read of one file, in a process of its own: a hang or a crash is its outcome too."""
    try:
        done = subprocess.run([sys.executable, __file__, "--core-one", str(library), str(path)],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=seconds)
        lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
        return (json.loads(lines[-1]) if done.returncode == 0 and lines else
                {"outcome": "crashed", "error": f"exit {done.returncode}: {done.stderr.strip()[-200:]}"})
    except subprocess.TimeoutExpired:
        return {"outcome": "hang", "error": f"past {seconds} s"}


def _sane(box) -> bool:
    if not box:
        return True  # a part with no geometry measured: nothing past SANE
    values = list(box.get("min") or []) + list(box.get("max") or [])
    return all(isinstance(v, (int, float)) and math.isfinite(v) and abs(v) <= SANE for v in values)


def sane(row: dict) -> bool:
    return row.get("outcome") == "ok" and all(_sane(m.get("box")) for m in row.get("measures", []))


def _close(a, b, bar: float, size: float) -> bool:
    return (isinstance(a, (int, float)) and isinstance(b, (int, float)) and math.isfinite(a) and math.isfinite(b)
            and abs(a - b) <= max(bar, bar * size))


def differences(eng: dict, core: dict) -> list[str]:
    """How the core's answer differs from the engine's sane one."""
    if core.get("outcome") != "ok":
        return [f"the core {core.get('outcome')}: {core.get('error', '')}"]
    found = []
    for name in ("parts", "names", "keys"):
        if eng.get(name) != core.get(name):
            found.append(f"{name} differ")
    for at, (one, other) in enumerate(zip(eng.get("measures", []), core.get("measures", []))):
        box_a, box_b = one.get("box") or {}, other.get("box") or {}
        if not box_a and not one.get("volume") and box_b:
            found.append(f"part {at}: empty in the engine's read, whole in the core's")
            continue
        corners_a = list(box_a.get("min") or []) + list(box_a.get("max") or [])
        corners_b = list(box_b.get("min") or []) + list(box_b.get("max") or [])
        size = max((abs(v) for v in corners_a), default=0.0)
        if len(corners_a) != len(corners_b) or not all(_close(a, b, POINT, size) for a, b in zip(corners_a, corners_b)):
            found.append(f"part {at}: box {box_a} != {box_b}")
        va, vb = one.get("volume"), other.get("volume")
        if (va is None) != (vb is None) or (va is not None and not _close(va, vb, VOLUME, abs(va))):
            found.append(f"part {at}: volume {va} != {vb}")
        if len(found) > 4:
            break
    return found


def variants(path: Path, count: int, folder: Path) -> list[Path]:
    """``count`` one-character variants of a STEP's data section, the same anywhere: a comma dropped, a comma
    doubled, a digit changed, in turn, at positions a fixed linear congruential generator picks."""
    text = path.read_bytes()
    start = text.find(b"DATA;")
    made = []
    state = 12345
    for n in range(count):
        kind = n % 3
        wanted = b"," if kind < 2 else b"0123456789"
        for _ in range(100000):
            state = (state * 1103515245 + 12345) & 0x7FFFFFFF
            at = start + 5 + state % (len(text) - start - 5)
            if text[at:at + 1] and text[at:at + 1] in wanted:
                break
        if kind == 0:
            changed = text[:at] + text[at + 1:]
        elif kind == 1:
            changed = text[:at] + b"," + text[at:]
        else:
            changed = text[:at] + bytes([48 + (text[at] - 48 + 1) % 10]) + text[at + 1:]
        target = folder / f"{path.stem}~{n}{path.suffix}"
        target.write_bytes(changed)
        made.append(target)
    return made


def main(argv: list[str]) -> int:
    if argv[:1] == ["--core-one"]:
        print(json.dumps(core_one(Path(argv[1]), Path(argv[2]))), flush=True)
        return 0
    if argv[:1] == ["--engine-one"]:
        try:
            row = engine_one(Path(argv[1]), Path(argv[2]) if len(argv) > 2 else None)
        except Exception as error:  # noqa: BLE001 -- the engine's refusal, whatever it raises
            row = {"outcome": "refused", "error": f"{type(error).__name__}: {error}"[:300]}
        print(json.dumps(row), flush=True)
        return 0
    refuse = []
    while "--refuse" in argv:
        at = argv.index("--refuse")
        refuse.append(argv[at + 1])
        del argv[at:at + 2]
    argv += refuse
    opts = {}
    for name in ("--library", "--variants", "--jobs", "--seconds", "--list", "--cache"):
        if name in argv:
            at = argv.index(name)
            opts[name] = argv[at + 1]
            del argv[at:at + 2]
    if "--list" in opts:  # a file of paths, one a line
        argv += [line for line in Path(opts["--list"]).read_text().splitlines() if line.strip()]
    if "--library" not in opts or not argv:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="libcad-accept-") as scratch:
        files = [Path(f) for f in argv]
        count = int(opts.get("--variants", 0))
        if count:
            for path in list(files):
                if path.suffix.lower() in (".step", ".stp"):
                    files += variants(path, count, Path(scratch))
                else:  # an .xbf with bytes after its tree, which the reader never reads
                    trailing = Path(scratch) / f"{path.stem}~trailing.xbf"
                    trailing.write_bytes(path.read_bytes() + bytes(64) + b"bytes after the tree")
                    files.append(trailing)
        with ThreadPoolExecutor(int(opts.get("--jobs", os.cpu_count() or 2))) as pool:
            seconds = float(opts.get("--seconds", ENGINE_SECONDS))
            cache = Path(opts["--cache"]) if "--cache" in opts else None
            if cache:
                cache.mkdir(parents=True, exist_ok=True)
            engine_rows = list(pool.map(lambda path: engine(path, seconds, cache), files))
            library = Path(opts["--library"]).resolve()
            core_rows = dict(zip(map(str, files), pool.map(lambda path: core_read(library, path, seconds), files)))
        tally = {"agree": 0, "false refusal": 0, "differ": 0, "the core opens what the engine does not": 0,
                 "refused alike": 0, "not refused alike": 0}
        wrong = []
        for path, eng in zip(files, engine_rows):
            core = core_rows.get(str(path), {"outcome": "crashed", "error": "no answer"})
            if str(path) in refuse:
                said = [(row.get("error") or "").partition(" was written in " if row is eng else
                                                           "it was written in ")[2] for row in (eng, core)]
                alike = (eng.get("outcome") == "refused" and core.get("outcome") == "refused" and said[0]
                         and said[0] == said[1] and eng["error"].startswith("DocumentCompatibilityError: "))
                found = [] if alike else [f"the engine {eng.get('outcome')}, the core {core.get('outcome')}"]
                verdict = "refused alike" if alike else "not refused alike"
            elif sane(eng):
                found = differences(eng, core)
                verdict = ("agree" if not found else "false refusal" if core.get("outcome") != "ok"
                           else "the core opens what the engine does not" if all("empty in the engine" in f for f in found)
                           else "differ")
            else:
                found = []
                verdict = "agree" if not sane(core) else "the core opens what the engine does not"
            tally[verdict] += 1
            print(json.dumps({"file": path.name, "engine": eng.get("outcome") + ("" if sane(eng) or eng.get("outcome") != "ok" else " (past SANE)"),
                              "core": core.get("outcome"), "verdict": verdict, **({"why": found} if found else {}),
                              **({"engine_error": eng["error"]} if eng.get("error") else {}),
                              **({"core_error": core["error"]} if core.get("error") else {})}), flush=True)
            if verdict in ("false refusal", "differ", "not refused alike"):
                wrong.append(path.name)
        print(f"{len(files)} files: " + ", ".join(f"{name} {n}" for name, n in tally.items()))
        if wrong:
            print("the core refuses or differs where the engine opens: " + ", ".join(wrong), file=sys.stderr)
        return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
