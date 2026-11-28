"""Reference outputs of cad's own engine for an .xbf: what the view core must answer, written to a folder.

    python reference.py OUT_DIR FILE.xbf|FILE.step [...]   (with cad's environment: `uv run python ...` in the repo)

A STEP is read as the engine serves one (serve._read_step): its conversion (serve._read_foreign) read as the .xbf
it is, named by the file's stem, its structure without where the file is and with no closure (a STEP holds none).

Per document, in OUT_DIR/<file stem>/:
  structure.json            what the core's vc_structure answers, as the engine has it (viewcore.h): document.Loaded's
                            structure() without where the file is (path, version), with the tessellation and the
                            build closure the file holds, as the engine serves an .xbf's (serve._closed)
  timing.json               seconds per stage, one thread, this process
  parts/<index>/key         the file's geometry key for the part
  parts/<index>/shape.bin   mesh.shape_bytes(shape, read=True); blake2b-128 of it is the key
  parts/<index>/mesh.xbm    mesh.mesh_shape(bytes, parallel=False).to_bytes()
  parts/<index>/elements.json, groups.json, measure.json   Topology(bytes).elements(), .groups(), .measured() (= mesh.measured(bytes))
Parts are numbered by document.Loaded.prototypes; parts sharing a key hold the same files.
"""
import hashlib, json, os, sys, time
from pathlib import Path



def served(loaded, path: Path) -> dict:
    """The structure as the core answers it (viewcore.h's vc_structure): the engine's, in the core's order."""
    from cad.engine.mesh_format import TESSELLATION
    from cad.engine.serve import _closed

    structure = _closed(loaded.structure(), path)
    found = {"name": structure["name"], "units": structure["units"], "tessellation": TESSELLATION}
    found.update((key, value) for key, value in structure.items() if key not in ("name", "units", "path", "version"))
    found["closure"] = found.pop("closure", None)  # a STEP holds none
    return found


def dump(path: Path, out: Path) -> dict:
    from cad.engine.document import Loaded, read_bytes
    from cad.engine.mesh import Topology, mesh_shape, shape_bytes

    timing = {}
    t = time.perf_counter()
    step = path.suffix.lower() in (".step", ".stp")
    if step:
        from cad.engine.serve import _read_foreign

        converted = Path(f"{path.stem}.xbf")
        loaded = Loaded(converted, read_bytes(_read_foreign(str(path), "reference")["xbf"], converted.name))
    else:
        loaded = Loaded(path)
    structure = loaded.structure()
    timing["read_s"] = time.perf_counter() - t
    out.mkdir(parents=True, exist_ok=True)
    found = served(loaded, path)
    if step:
        found["closure"] = None
    (out / "structure.json").write_text(json.dumps(found, separators=(",", ":"), ensure_ascii=False))
    done: dict[str, Path] = {}
    stages = {"shape_bytes_s": 0.0, "mesh_s": 0.0, "elements_s": 0.0, "measure_s": 0.0}
    for prototype in loaded.prototypes:
        folder = out / "parts" / str(prototype.index)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "key").write_text(prototype.key)
        if prototype.key in done:  # same geometry: same answers
            for name in ("shape.bin", "mesh.xbm", "elements.json", "groups.json", "measure.json"):
                (folder / name).write_bytes((done[prototype.key] / name).read_bytes())
            continue
        t = time.perf_counter(); data = shape_bytes(prototype.shape, read=True); stages["shape_bytes_s"] += time.perf_counter() - t
        # A part's key is its bytes' digest, but where the document named a key its parts do not all make (a STEP's
        # conversion keys a copy of another part's topology as the original's: document._checked_keys).
        assert step or hashlib.blake2b(data, digest_size=16).hexdigest() == prototype.key, "key is not blake2b of the shape bytes"
        (folder / "shape.bin").write_bytes(data)
        t = time.perf_counter(); body = mesh_shape(data, parallel=False).to_bytes(); stages["mesh_s"] += time.perf_counter() - t
        (folder / "mesh.xbm").write_bytes(body)
        t = time.perf_counter(); topology = Topology(data); elements = topology.elements(); stages["elements_s"] += time.perf_counter() - t
        (folder / "elements.json").write_text(json.dumps(elements, separators=(",", ":")))
        (folder / "groups.json").write_text(json.dumps(elements["groups"], separators=(",", ":")))
        # As the engine measures a part after its table: from the table's topology (the same answer as measured()).
        t = time.perf_counter(); facts = topology.measured(); stages["measure_s"] += time.perf_counter() - t
        (folder / "measure.json").write_text(json.dumps(facts, separators=(",", ":")))
        done[prototype.key] = folder
    timing.update(stages)
    timing = {k: round(v, 4) for k, v in timing.items()}
    timing.update(parts=len(loaded.prototypes), keys=len(done), instances=len(structure["instances"]))
    (out / "timing.json").write_text(json.dumps(timing))
    return {"file": path.name, **timing}


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for name in sys.argv[2:]:
        print(json.dumps(dump(Path(name).resolve(), root / Path(name).stem)), flush=True)
