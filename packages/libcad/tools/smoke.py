"""Run the native build of the view core (tools/native.sh) on .xbf files and write what it answers, in
bench/reference.py's layout: what tools/compare.py holds against cad's engine, and the module's answers
(tools/dump.mjs) against.

    python tools/smoke.py --native libcad.so [--picks 100] [--exports] [--parts DIR] OUT_DIR FILE.xbf|FILE.step [...]

Per document, in OUT_DIR/<file stem>/: structure.json, timing.json, parts/<index>/{key, shape.bin, mesh.xbm,
unmeshed.json, elements.json, groups.json, measure.json}, and with --exports exports/{step,stl,threemf,glb}. Parts sharing
a key hold the same files, as the reference's do. Each part's shape bytes are opened by themselves too (cad_open_shape),
as cad's engine hands a part to a process of its own, and must answer what the document's part does, byte for byte:
its shape bytes, mesh, unmeshed faces, table, groups, measures and first face's facts (it exits 1 where one differs). timing.json holds seconds per stage (open, structure, then shape bytes, mesh,
elements and measure summed over the distinct keys, each export) and cad_fact's median latency over random picks (all,
a part's first, later ones). One thread.

With --parts DIR, no file is read: each document is opened from what tools/describe.py wrote of its build in
DIR/<file stem>/ (description.json, and parts/<key>.bin given by key: cad_parts_lacking_canonical,
cad_part_give_canonical, cad_open_parts), and answers into the same layout, so tools/compare.py --exact holds a
document of parts to the one read from the .xbf of the same build. A part the library answers another key for than
its file's name is an error; each document's parts are let go after it (cad_parts_keep_canonical).
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
# The exports the core writes, by the viewer's format name (hosts/web/libcad.js's EXPORTS).
EXPORTS = {"step": "cad_step", "stl": "cad_stl", "threemf": "cad_3mf", "glb": "cad_glb"}


class NativeCore:
    """The same ABI from a native shared library (tools/native.sh): the core's C++ on the native kernel, to tell a
    difference of the port from one of WebAssembly."""

    def __init__(self, library: Path):
        import ctypes

        t = time.perf_counter()
        self.lib = ctypes.CDLL(str(library))
        self.compile_s, self.instantiate_s = 0.0, time.perf_counter() - t
        self.ctypes = ctypes
        u32p = ctypes.POINTER(ctypes.c_uint32)
        for name in ("cad_structure", "cad_shape_bytes", "cad_mesh", "cad_unmeshed", "cad_fact", "cad_groups", "cad_elements",
                     "cad_measure", "cad_part_give_canonical", "cad_parts_lacking_canonical", *EXPORTS.values()):
            getattr(self.lib, name).restype = ctypes.c_void_p
        self.lib.cad_last_error.restype = ctypes.c_char_p
        self.lib.cad_free.argtypes = [ctypes.c_void_p]
        self.out_len = ctypes.c_uint32()
        self.u32p = u32p

    def call(self, name, *args):
        return getattr(self.lib, name)(*args)

    def error(self) -> str:
        return self.lib.cad_last_error().decode()

    def result(self, name, *args) -> bytes:
        at = getattr(self.lib, name)(*args, self.ctypes.byref(self.out_len))
        if not at:
            raise RuntimeError(f"{name}{args}: {self.error()}")
        data = self.ctypes.string_at(at, self.out_len.value)
        self.lib.cad_free(self.ctypes.c_void_p(at))
        return data

    def open_shape(self, data: bytes) -> int:
        handle = self.lib.cad_open_shape(data, len(data))
        if not handle:
            raise RuntimeError(f"cad_open_shape: {self.error()}")
        return handle

    def open_parts(self, folder: Path) -> int:
        """The document of a build described in ``folder`` (tools/describe.py): the parts the library lacks given,
        then the description opened."""
        description = (folder / "description.json").read_bytes()
        keys = sorted({entry["part"] for entry in json.loads(description)["order"] if "part" in entry})
        joined = "".join(keys).encode()
        for key in json.loads(self.result("cad_parts_lacking_canonical", joined, len(joined))):
            data = (folder / "parts" / f"{key}.bin").read_bytes()
            given = self.result("cad_part_give_canonical", data, len(data)).decode()
            if given != key:
                raise RuntimeError(f"cad_part_give_canonical answers {given} for the part described as {key}")
        handle = self.lib.cad_open_parts(description, len(description))
        if not handle:
            raise RuntimeError(f"cad_open_parts: {self.error()}")
        return handle

    def open(self, data: bytes, stem: str = "", step: bool = False) -> int:
        name = stem.encode()
        opener = "cad_open_step" if step else "cad_open_xbf"
        handle = getattr(self.lib, opener)(data, len(data), name, len(name))
        if not handle:
            raise RuntimeError(f"{opener}: {self.error()}")
        return handle


# What each part's folder holds (bench/reference.py's PART_FILES).
PART_FILES = ("shape.bin", "mesh.xbm", "unmeshed.json", "elements.json", "groups.json", "measure.json")


def alone(core, doc: int, index: int, folder: Path) -> None:
    """A part's shape bytes opened by themselves (cad_open_shape) answer what the document's part does: what the
    engine's pool processes ask of it. A difference is an error."""
    part = core.open_shape(core.result("cad_shape_bytes", doc, index))
    try:
        for name, file in (("cad_shape_bytes", "shape.bin"), ("cad_mesh", "mesh.xbm"), ("cad_unmeshed", "unmeshed.json"),
                           ("cad_elements", "elements.json"), ("cad_groups", "groups.json"), ("cad_measure", "measure.json")):
            if core.result(name, part, 0) != (folder / file).read_bytes():
                raise RuntimeError(f"part {index}'s shape bytes opened alone answer {name} otherwise than the document")
        if core.result("cad_fact", part, 0, 0, 1) != core.result("cad_fact", doc, index, 0, 1):
            raise RuntimeError(f"part {index}'s shape bytes opened alone answer cad_fact otherwise than the document")
        if core.call("cad_structure", part, core.ctypes.byref(core.out_len)):
            raise RuntimeError("a part's shape bytes opened alone answered a structure")
    finally:
        core.call("cad_close", part)


def dump(core, path: Path, out: Path, picks: int, exports: bool = False, parts: Path | None = None) -> dict:
    timing = {"compile_s": core.compile_s, "instantiate_s": core.instantiate_s}
    if parts is not None:
        t = time.perf_counter(); doc = core.open_parts(parts / path.stem); timing["open_s"] = time.perf_counter() - t
    else:
        data = path.read_bytes()
        t = time.perf_counter(); doc = core.open(data, path.stem, path.suffix.lower() in (".step", ".stp")); timing["open_s"] = time.perf_counter() - t
    t = time.perf_counter(); structure = core.result("cad_structure", doc); timing["structure_s"] = time.perf_counter() - t
    out.mkdir(parents=True, exist_ok=True)
    (out / "structure.json").write_bytes(structure)
    prototypes = json.loads(structure)["prototypes"]
    stages = {"shape_bytes_s": 0.0, "mesh_s": 0.0, "elements_s": 0.0, "measure_s": 0.0}
    done: dict[str, Path] = {}
    counts = []
    for prototype in prototypes:
        index = prototype["index"]
        folder = out / "parts" / str(index)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "key").write_text(prototype["key"])
        if prototype["key"] in done:
            for name in PART_FILES:
                (folder / name).write_bytes((done[prototype["key"]] / name).read_bytes())
            continue
        for stage, name, file in (("shape_bytes_s", "cad_shape_bytes", "shape.bin"), ("mesh_s", "cad_mesh", "mesh.xbm"),
                                  ("elements_s", "cad_elements", "elements.json"), ("measure_s", "cad_measure", "measure.json")):
            t = time.perf_counter(); body = core.result(name, doc, index); stages[stage] += time.perf_counter() - t
            (folder / file).write_bytes(body)
        (folder / "groups.json").write_bytes(core.result("cad_groups", doc, index))
        (folder / "unmeshed.json").write_bytes(core.result("cad_unmeshed", doc, index))
        alone(core, doc, index, folder)
        elements = json.loads((folder / "elements.json").read_bytes())
        counts.append((index, len(elements["faces"]), len(elements["edges"]), len(elements["vertices"])))
        done[prototype["key"]] = folder
    timing.update(stages)
    # A pick: one element's facts, on a part already asked once (its topology read), random parts and elements.
    rng = random.Random(1)
    cold, warm, seen = [], [], set()  # a part's first pick reads its topology from the bytes; later ones do not
    for _ in range(picks):
        index, faces, edges, vertices = rng.choice(counts)
        kind = rng.choice([k for k, n in ((0, faces), (1, edges), (2, vertices)) if n])
        ordinal = rng.randint(1, (faces, edges, vertices)[kind])
        t = time.perf_counter(); core.result("cad_fact", doc, index, kind, ordinal)
        (warm if index in seen else cold).append(time.perf_counter() - t)
        seen.add(index)
    if cold or warm:
        timing["fact_median_s"] = statistics.median(cold + warm)
    if cold:
        timing["fact_cold_median_s"] = statistics.median(cold)
    if warm:
        timing["fact_warm_median_s"] = statistics.median(warm)
    if exports:
        (out / "exports").mkdir(exist_ok=True)
        for format, name in EXPORTS.items():
            t = time.perf_counter(); body = core.result(name, doc); timing[f"{format}_s"] = time.perf_counter() - t
            (out / "exports" / format).write_bytes(body)
    core.call("cad_close", doc)
    if parts is not None:
        core.call("cad_parts_keep_canonical", b"", 0)
    timing = {k: round(v, 6) for k, v in timing.items()}
    timing.update(parts=len(prototypes), keys=len(done), instances=len(json.loads(structure)["instances"]))
    (out / "timing.json").write_text(json.dumps(timing))
    return {"file": path.name, **timing}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--native", type=Path, required=True, help="a native build of the core (tools/native.sh)")
    parser.add_argument("--picks", type=int, default=100)
    parser.add_argument("--exports", action="store_true", help="also write the document's four exports")
    parser.add_argument("--parts", type=Path, help="open each document from what tools/describe.py wrote of its build "
                        "here, with no file")
    parser.add_argument("out", type=Path)
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    for name in args.files:
        core = NativeCore(args.native)
        print(json.dumps(dump(core, name.resolve(), args.out / name.stem, args.picks, args.exports, args.parts)),
              flush=True)
