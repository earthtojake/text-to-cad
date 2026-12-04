"""Reference outputs of cad's own engine for an .xbf: what the view core must answer, written to a folder.

    python reference.py OUT_DIR FILE.xbf|FILE.step [...]   (with cad's environment: `uv run python ...` in the repo)

A STEP is read as the engine served one before libcad read it for the engine (``foreign``: document.Loaded's read,
each part keyed by the file's digest and the part's label, the document named by the file's stem where it has several
roots), its structure without where the file is and with no closure (a STEP holds none), each part's answers made
from the shape bytes the read serves. ``document`` and ``foreign`` are the engine's reads as its own Python made them
in its reader processes, which libcad answers now: the reference it is held to, here and in the engine's own tests
(tests/python/packages/cad/engine/test_reads.py).

Per document, in OUT_DIR/<file stem>/:
  structure.json            what the core's cad_structure answers, as the engine has it (libcad.h): document.Loaded's
                            structure() without where the file is (path, version), with the tessellation and the
                            build closure the file holds, as the engine serves an .xbf's (serve._closed)
  timing.json               seconds per stage, one thread, this process
  parts/<index>/key         the file's geometry key for the part
  parts/<index>/shape.bin   document.part_bytes(shape, writer): the bytes as read, made canonical by libcad for a
                            document of the canonical rule (xbf/10); blake2b-128 of it is the key
  parts/<index>/mesh.xbm    mesh.mesh_shape(bytes, parallel=False).to_bytes()
  parts/<index>/unmeshed.json  that mesh's unmeshed faces (Mesh.unmeshed), each ordinal as text with what is said of it
  parts/<index>/elements.json, groups.json, measure.json   facts.Topology(bytes).elements(), .groups(), .measured()
Parts are numbered by document.Loaded.prototypes; parts sharing a key hold the same files.
"""
import hashlib, json, os, sys, time
from pathlib import Path



def served(loaded, path: Path) -> dict:
    """The structure as the core answers it (libcad.h's cad_structure): the engine's, in the core's order."""
    from cad._engine.mesh_format import TESSELLATION
    from cad._engine.serve import _closed

    structure = _closed(loaded.structure(), path)
    found = {"name": structure["name"], "units": structure["units"], "tessellation": TESSELLATION}
    found.update((key, value) for key, value in structure.items() if key not in ("name", "units", "path", "version"))
    found["closure"] = found.pop("closure", None)  # a STEP holds none
    return found


def document(path: Path) -> tuple:
    """An .xbf read as the engine's reader process read it in Python, before libcad: its
    structure (document.Loaded.structure()), its version (the file's state), each part's shape bytes by key, and each
    key's name."""
    from cad._engine.document import Loaded, part_bytes

    loaded = Loaded(path)
    return (loaded.structure(), loaded.version, {p.key: part_bytes(p.shape, loaded.writer) for p in loaded.prototypes},
            {p.key: p.name for p in loaded.prototypes})


def foreign(path: Path, digest: str) -> dict:
    """A STEP read as the engine's reader process read it in Python, before libcad, and named as it then named
    it: its structure (document.Loaded.structure(), each part keyed
    step-<the file's digest>-<its label's entry>; named by the file's stem where the file has several free shapes, or
    none) and each part's shape bytes by key."""
    from OCP.collections import Sequence_TDF_Label
    from OCP.XCAFDoc import XCAFDoc_DocumentTool

    from cad._engine.document import Loaded
    from cad._engine.mesh import shape_bytes

    loaded = Loaded(path)
    keys = {p.key: f"step-{digest[:20]}-{p.entry}" for p in loaded.prototypes}
    structure = loaded.structure()
    structure["prototypes"] = [{**prototype, "key": keys[prototype["key"]]} for prototype in structure["prototypes"]]
    shapes = {}
    for p in loaded.prototypes:
        shapes[keys[p.key]] = shape_bytes(p.shape, read=True)
    free = Sequence_TDF_Label()
    XCAFDoc_DocumentTool.ShapeTool_s(loaded.doc.Main()).GetFreeShapes(free)
    if free.Length() != 1:  # several free shapes: the document is named by its file
        structure["name"] = path.stem
        structure["tree"] = {**structure["tree"], "name": path.stem}
    return {"structure": structure, "shapes": shapes}


def step_read(path: Path) -> tuple[dict, list[tuple[int, str, bytes]]]:
    """A STEP as the engine serves it (``foreign``): its structure as the core answers it, and each prototype's
    index, key and shape bytes."""
    from cad._engine.mesh_format import TESSELLATION

    read = foreign(path, hashlib.blake2b(path.read_bytes(), digest_size=20).hexdigest())
    structure = dict(read["structure"])
    found = {"name": structure["name"], "units": structure["units"], "tessellation": TESSELLATION}
    found.update((key, value) for key, value in structure.items() if key not in ("name", "units", "path", "version"))
    found["closure"] = None
    return found, [(p["index"], p["key"], read["shapes"][p["key"]]) for p in structure["prototypes"]]


# What each part's folder holds, the same files in every layout (tools/smoke.py's, tools/dump.mjs's).
PART_FILES = ("shape.bin", "mesh.xbm", "unmeshed.json", "elements.json", "groups.json", "measure.json")


def dump(path: Path, out: Path) -> dict:
    from cad._engine.document import Loaded, part_bytes
    from facts import Topology  # the engine's facts as its Python measured them (bench/facts.py)
    from cad._engine.mesh import mesh_shape

    timing = {}
    t = time.perf_counter()
    step = path.suffix.lower() in (".step", ".stp")
    if step:
        found, parts = step_read(path)
    else:
        loaded = Loaded(path)
        found = served(loaded, path)
        parts = [(p.index, p.key, None) for p in loaded.prototypes]
        shapes = {p.index: p.shape for p in loaded.prototypes}
        writer = loaded.writer
    timing["read_s"] = time.perf_counter() - t
    out.mkdir(parents=True, exist_ok=True)
    (out / "structure.json").write_text(json.dumps(found, separators=(",", ":"), ensure_ascii=False))
    done: dict[str, Path] = {}
    stages = {"shape_bytes_s": 0.0, "mesh_s": 0.0, "elements_s": 0.0, "measure_s": 0.0}
    for index, key, given in parts:
        folder = out / "parts" / str(index)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "key").write_text(key)
        if key in done:  # same geometry: same answers
            for name in PART_FILES:
                (folder / name).write_bytes((done[key] / name).read_bytes())
            continue
        t = time.perf_counter(); data = given if step else part_bytes(shapes[index], writer); stages["shape_bytes_s"] += time.perf_counter() - t
        # A model's key is its part's bytes' digest; a STEP's names the file and the part's label.
        assert step or hashlib.blake2b(data, digest_size=16).hexdigest() == key, "key is not blake2b of the shape bytes"
        (folder / "shape.bin").write_bytes(data)
        t = time.perf_counter(); meshed = mesh_shape(data, parallel=False); body = meshed.to_bytes(); stages["mesh_s"] += time.perf_counter() - t
        (folder / "mesh.xbm").write_bytes(body)
        (folder / "unmeshed.json").write_text(json.dumps({str(k): v for k, v in meshed.unmeshed.items()}, separators=(",", ":")))
        t = time.perf_counter(); topology = Topology(data); elements = topology.elements(); stages["elements_s"] += time.perf_counter() - t
        (folder / "elements.json").write_text(json.dumps(elements, separators=(",", ":")))
        (folder / "groups.json").write_text(json.dumps(elements["groups"], separators=(",", ":")))
        # As the engine measures a part after its table: from the table's topology (the same answer as measured()).
        t = time.perf_counter(); facts = topology.measured(); stages["measure_s"] += time.perf_counter() - t
        (folder / "measure.json").write_text(json.dumps(facts, separators=(",", ":")))
        done[key] = folder
    timing.update(stages)
    timing = {k: round(v, 4) for k, v in timing.items()}
    timing.update(parts=len(parts), keys=len(done), instances=len(found["instances"]))
    (out / "timing.json").write_text(json.dumps(timing))
    return {"file": path.name, **timing}


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for name in sys.argv[2:]:
        print(json.dumps(dump(Path(name).resolve(), root / Path(name).stem)), flush=True)
