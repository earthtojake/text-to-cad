"""What CI holds of each platform's wheel (.github/workflows/libcad.yml): the native library as built, the wheel as
built, the wheel of the modules alone as installed, and one platform's answers against another's.

    python tools/wheelcheck.py library LIB [--record FILE]
    python tools/wheelcheck.py wheel WHEEL [--library-record FILE] [--record FILE]
    python tools/wheelcheck.py modules-only                    # by the Python the modules' wheel is installed in
    python tools/wheelcheck.py compare REF_DIR OUT_DIR [--record FILE]
    python tools/wheelcheck.py summary RECORDS_DIR --reference TARGET   # Markdown, for the run's summary

``library``: the library exports the ABI's functions (include/libcad.h) and no other symbol, and needs nothing but
the system's own libraries (ALLOWED, per format: no C++ runtime, no X11, OpenGL, fontconfig or FreeType); a
macOS library is built for macOS 11.0 (MACOS_DEPLOYMENT_TARGET, scripts/occt-config.sh) and signed. Read with the
platform's own tools: readelf and nm (ELF), otool, nm and codesign (Mach-O), objdump (PE).

``wheel``: the wheel's name is the package's version and its tag, it carries that very library (by its SHA-256; the
wheel of the modules alone, none), the modules its manifest lists, OCCT's licence texts and the notice; a manylinux wheel is one
auditwheel (on PATH) finds consistent with its tag.

``compare``: REF_DIR and OUT_DIR each hold xbf/ and step/, tools/smoke.py's folders of the same documents. Each is held
by tools/compare.py, the bars the modules are held to: an .xbf's answers by the parity bar, a STEP's with --libm
(the two platforms' C maths libraries may round OCCT's STEP transfer apart in a last bit: a part's shape bytes
counted, not failed). Beside that verdict, the largest relative difference of any number two answers hold at the same
place (the structure's, the elements', groups' and measures' JSON; a mesh's node positions and normals where the two
meshes hold the same triangles; every number of a STEP export where the two hold the same text between them), so
what the bars let pass is said, not only that it passed. One rule is compare.py's but for another platform: a STEP
export compare.py holds byte for byte may differ there in a number's last bits (STEP_APART). Standard library
only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools"))
sys.path.insert(0, str(HERE / "scripts"))
import sources  # noqa: E402 - scripts/sources.py, the digest a wheel carries

# What a library may need, per format: the system's C library and the libraries every installation of the system
# has. Everything else -- a C++ runtime, a compiler's runtime, a window system, OpenGL, fonts -- fails.
ALLOWED = {
    "elf": [r"libc\.so\.6", r"libm\.so\.6", r"libpthread\.so\.0", r"libdl\.so\.2", r"librt\.so\.1",
            r"ld-linux-[\w-]+\.so\.\d"],
    "macho": [r"/usr/lib/libSystem\.B\.dylib", r"/usr/lib/libc\+\+\.1\.dylib"],
    "pe": [r"kernel32\.dll", r"advapi32\.dll", r"user32\.dll", r"gdi32\.dll", r"ws2_32\.dll", r"wsock32\.dll",
           r"shell32\.dll", r"psapi\.dll", r"winmm\.dll", r"ole32\.dll", r"windowscodecs\.dll", r"msvcrt\.dll", r"api-ms-win-crt-[\w-]+\.dll",
           r"api-ms-win-core-[\w-]+\.dll", r"bcrypt\.dll"],
}
NAMES = {"elf": "libcad.so", "macho": "libcad.dylib", "pe": "libcad.dll"}
# OCCT's licence texts, and the notice that the modules use OCCT, which go wherever the modules go (licenses/).
LICENCES = ("LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt", "NOTICE.txt")


def run(*command: str) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def functions() -> set[str]:
    """The ABI's functions, by the header, as scripts/library.sh exports them."""
    return set(re.findall(r"\b(cad_[a-z0-9_]*)\(", (HERE / "include" / "libcad.h").read_text(encoding="utf-8")))


def deployment_target() -> str:
    found = re.search(r"^MACOS_DEPLOYMENT_TARGET=(\S+)", (HERE / "scripts" / "occt-config.sh").read_text(), re.M)
    return found[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def library(path: Path) -> dict:
    head = path.read_bytes()[:4]
    kind = "elf" if head == b"\x7fELF" else "macho" if head in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe") else \
        "pe" if head[:2] == b"MZ" else None
    if kind is None:
        raise SystemExit(f"{path}: no ELF, Mach-O or PE file")
    record = {"library": path.name, "format": kind, "bytes": path.stat().st_size, "sha256": sha256(path)}
    wrong = []
    if path.name != NAMES[kind]:
        wrong.append(f"named {path.name}, where cad._libcad loads {NAMES[kind]}")
    if kind == "elf":
        exported = {line.split()[-1].split("@")[0] for line in run("nm", "-D", "--defined-only", str(path)).splitlines()
                    if line.strip()}
        needed = re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", run("readelf", "-d", str(path)))
        glibc = re.findall(r"GLIBC_(\d+)\.(\d+)", run("readelf", "-V", str(path)))
        record["glibc"] = ".".join(map(str, max((int(a), int(b)) for a, b in glibc))) if glibc else None
        record["machine"] = re.search(r"Machine:\s+(.+)", run("readelf", "-h", str(path)))[1].strip()
    elif kind == "macho":
        exported = {line.split()[-1][1:] for line in run("nm", "-gU", str(path)).splitlines() if line.strip()}
        commands = run("otool", "-l", str(path))
        needed = re.findall(r"cmd LC_(?:LOAD|LOAD_WEAK|REEXPORT)_DYLIB\n\s+cmdsize \d+\n\s+name (\S+)", commands)
        targets = set(re.findall(r"\bminos (\S+)", commands))
        record["minos"] = sorted(targets)
        record["machine"] = run("lipo", "-archs", str(path)).strip()
        if targets != {deployment_target()}:
            wrong.append(f"built for macOS {sorted(targets)}, not {deployment_target()}")
        signed = subprocess.run(["codesign", "--verify", "--verbose", str(path)], capture_output=True, text=True)
        record["signed"] = signed.returncode == 0
        if not record["signed"]:
            wrong.append(f"not validly signed: {signed.stderr.strip()}")
    else:
        dump = run("objdump", "-p", str(path))
        # The export table's names, one a line, "[   0] cad_abi_version" (binutils prints more before the name since 2.40).
        table = dump.split("[Ordinal/Name Pointer] Table", 1)[1] if "[Ordinal/Name Pointer] Table" in dump else ""
        exported = set(re.findall(r"^\s*\[\s*\d+\].*?(\S+)$", table.split("\n\n", 1)[0], re.M))
        needed = re.findall(r"DLL Name: (\S+)", dump)
        record["machine"] = re.search(r"file format (\S+)", run("objdump", "-f", str(path)))[1]
    expected = functions()
    record["exports"] = len(exported)
    record["dependencies"] = needed
    if exported != expected:
        wrong.append(f"exports {sorted(exported - expected)[:8]} besides the ABI's, lacks {sorted(expected - exported)}")
    unexpected = [name for name in needed if not any(re.fullmatch(p, name, re.I) for p in ALLOWED[kind])]
    if unexpected:
        wrong.append(f"needs {unexpected}, which a stock system may lack")
    record["ok"] = not wrong
    record["wrong"] = wrong
    return record


def wheel(path: Path, built: dict | None) -> dict:
    version = (HERE / "VERSION").read_text().strip()
    found = re.fullmatch(r"libcad-([^-]+)-py3-none-([\w.]+)\.whl", path.name)
    record = {"wheel": path.name, "bytes": path.stat().st_size, "sha256": sha256(path), "library": built}
    wrong = []
    if not found or found[1] != version:
        wrong.append(f"named {path.name}: not libcad {version}'s py3-none wheel")
    tag = found[2] if found else ""
    record["tag"] = tag
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        carried = [name for name in names if name in {f"cad/_libcad/{library}" for library in NAMES.values()}]
        if tag == "any":
            if carried:
                wrong.append(f"the wheel of the modules alone carries {carried}")
        elif built is None:
            wrong.append("a platform's wheel is checked against its library's record (--library-record)")
        elif carried != [f"cad/_libcad/{built['library']}"]:
            wrong.append(f"carries {carried}, not cad/_libcad/{built['library']}")
        elif hashlib.sha256(archive.read(carried[0])).hexdigest() != built["sha256"]:
            wrong.append(f"its {carried[0]} is not the library checked")
        manifest = json.loads(archive.read("cad/_libcad/modules/manifest.json"))["modules"]
        record["modules"] = [module["wasm"] for module in manifest]
        for module in manifest:
            data = archive.read(f"cad/_libcad/modules/{module['wasm']}")
            if data[:4] != b"\0asm" or (hashlib.sha256(data).hexdigest(), len(data)) != (module["sha256"], module["bytes"]):
                wrong.append(f"its module {module['wasm']} is not the manifest's")
        for folder in ("cad/_libcad/licenses", "cad/_libcad/modules"):
            missing = [text for text in LICENCES if f"{folder}/{text}" not in names]
            if missing:
                wrong.append(f"{folder} lacks {missing}")
        if not manifest:
            wrong.append("its manifest lists no module")
        # The digest of the sources it was built from (scripts/sources.py): the tree's, which built it.
        record["sources"] = archive.read("cad/_libcad/SOURCES").decode().strip() if "cad/_libcad/SOURCES" in names else None
        if record["sources"] != sources.digest():
            wrong.append(f"carries the sources' digest {record['sources']}, not this tree's {sources.digest()}")
    if tag.startswith("manylinux_"):
        # auditwheel names the most compatible tag the wheel's symbols allow; the wheel's own must be that or newer.
        said = run("auditwheel", "show", str(path))
        allows = re.search(r'consistent\s+with\s+the\s+following\s+platform\s+tag:\s+"manylinux_(\d+)_(\d+)_(\w+)"', said)
        claims = re.fullmatch(r"manylinux_(\d+)_(\d+)_(\w+)", tag)
        record["auditwheel"] = " ".join(allows[0].split()) if allows else said.strip()[-300:]
        if not allows or not claims or allows[3] != claims[3] or \
                (int(allows[1]), int(allows[2])) > (int(claims[1]), int(claims[2])):
            wrong.append(f"auditwheel does not agree with {tag}: {record['auditwheel']}")
        if "external shared libraries are required" in said:
            wrong.append("auditwheel finds a library the wheel needs and no manylinux system has")
    record["ok"] = not wrong
    record["wrong"] = wrong
    return record


def modules_only() -> list[str]:
    import cad._libcad  # the installed wheel's

    wrong = []
    if cad._libcad.library() is not None:
        wrong.append(f"the wheel of the modules alone carries a library: {cad._libcad.library()}")
    folder = cad._libcad.modules()
    listed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["modules"]
    if not listed:
        wrong.append("its manifest lists no module")
    for module in listed:
        data = (folder / module["wasm"]).read_bytes()
        if data[:4] != b"\0asm" or (hashlib.sha256(data).hexdigest(), len(data)) != (module["sha256"], module["bytes"]):
            wrong.append(f"{module['wasm']} is not the manifest's")
    try:
        cad._libcad.open(b"")
        wrong.append("open answered with no library")
    except cad._libcad.Refused as refused:
        if "\n" in str(refused) or "no native library" not in str(refused):
            wrong.append(f"open refused otherwise than in its one line: {refused!r}")
    return wrong


# A STEP export written on another platform: the same text, every number within STEP_APART of the reference's,
# relative to the larger of the two and 1 (a length in mm, a direction's component), as compare.py holds a
# structure's numbers. The C maths libraries round OCCT's STEP writer apart in a last bit now and then (measured: a
# coordinate of about 1e-14 mm, 8.9e-16 apart); compare.py holds the modules' STEP byte for byte, their maths being
# the same everywhere.
STEP_APART = 1e-12
NUMBER = rb"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?"


def step_apart(a: bytes, b: bytes) -> float | None:
    """How far apart two STEP files' numbers are (STEP_APART's measure), or None where their text differs."""
    if re.split(NUMBER, a) != re.split(NUMBER, b):
        return None
    pairs = zip(re.findall(NUMBER, a), re.findall(NUMBER, b))
    return max((abs(float(x) - float(y)) / max(abs(float(x)), abs(float(y)), 1.0) for x, y in pairs if x != y),
               default=0.0)


class Spread:
    """The largest difference of numbers held at the same place, and where: relative to the larger of the two and 1
    (a JSON number, a STEP's), or to the part's size (a mesh's coordinate), since near zero a number's own magnitude
    says nothing of how far apart two are."""

    def __init__(self):
        self.largest, self.where, self.numbers = 0.0, "", 0

    def add(self, a: float, b: float, where: str, scale: float = 0.0) -> None:
        self.numbers += 1
        if a == b:
            return
        if math.isnan(a) or math.isnan(b) or math.isinf(a) or math.isinf(b):
            relative = math.inf
        else:
            relative = abs(a - b) / max(abs(a), abs(b), scale)
        if relative > self.largest:
            self.largest, self.where = relative, where

    def json(self, a, b, where: str) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for key in a.keys() & b.keys():
                self.json(a[key], b[key], f"{where}/{key}")
        elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            for i, (x, y) in enumerate(zip(a, b)):
                self.json(x, y, f"{where}[{i}]")
        elif type(a) in (int, float) and type(b) in (int, float) and (type(a) is float or type(b) is float):
            self.add(float(a), float(b), where, 1.0)

    def mesh(self, a: bytes, b: bytes, where: str) -> None:
        import compare

        one, other = compare.mesh(a), compare.mesh(b)
        if one["counts"] != other["counts"] or one["indices"] != other["indices"] or one["faces"] != other["faces"]:
            return  # another triangulation: compare.py's bars hold it, face by face; no number pairs with another
        extent = max((abs(v) for v in one["positions"]), default=0.0)
        for name, scale in (("positions", extent), ("normals", 1.0), ("points", extent), ("vertices", extent)):
            for i, (p, q) in enumerate(zip(one[name], other[name])):
                self.add(p, q, f"{where} {name} {i}", scale)

    def text(self, a: bytes, b: bytes, where: str) -> bool:
        """A STEP's numbers, where the two files are the same text between them; False where they are not."""
        if re.split(NUMBER, a) != re.split(NUMBER, b):
            return False
        for i, (x, y) in enumerate(zip(re.findall(NUMBER, a), re.findall(NUMBER, b))):
            self.add(float(x), float(y), f"{where} number {i}", 1.0)
        return True


def spread(ref: Path, out: Path) -> Spread:
    found = Spread()
    for model in sorted(p for p in ref.iterdir() if (p / "structure.json").is_file()):
        other = out / model.name
        name = f"{ref.name}/{model.name}"
        found.json(json.loads((model / "structure.json").read_bytes()), json.loads((other / "structure.json").read_bytes()),
                   f"{name} structure")
        for part in sorted((model / "parts").iterdir(), key=lambda p: int(p.name)):
            for file in ("elements.json", "groups.json", "measure.json"):
                found.json(json.loads((part / file).read_bytes()), json.loads((other / "parts" / part.name / file).read_bytes()),
                           f"{name} part {part.name} {file}")
            found.mesh((part / "mesh.xbm").read_bytes(), (other / "parts" / part.name / "mesh.xbm").read_bytes(),
                       f"{name} part {part.name} mesh")
        step = model / "exports" / "step"
        if step.is_file() and (other / "exports" / "step").is_file():
            found.text(step.read_bytes(), (other / "exports" / "step").read_bytes(), f"{name} STEP export")
    return found


def compare_answers(ref: Path, out: Path) -> dict:
    import compare

    record = {"models": 0, "failing": [], "shape_bytes_apart": 0, "other_triangles": 0, "exports_same_shape": 0,
              "step_exports_apart": 0, "step_export_largest": 0.0}
    for kind, libm in (("xbf", False), ("step", True)):
        for model in sorted(p.name for p in (ref / kind).iterdir() if (p / "structure.json").is_file()):
            if not (out / kind / model / "structure.json").is_file():
                record["failing"].append({"model": f"{kind}/{model}", "missing": True})
                continue
            report = compare.compare(ref / kind / model, out / kind / model, libm=libm)
            exports = report.get("exports", {})
            if exports.get("step") == "differ":
                apart = step_apart((ref / kind / model / "exports" / "step").read_bytes(),
                                   (out / kind / model / "exports" / "step").read_bytes())
                if apart is not None and apart <= STEP_APART:
                    exports["step"] = "numbers apart within STEP_APART"
                    record["step_exports_apart"] += 1
                    record["step_export_largest"] = max(record["step_export_largest"], apart)
                    # compare.py's verdict, with the STEP export so held.
                    report["ok"] = (report["structure"] == "ok" and (libm or report["shape_bytes"] == "identical")
                                    and not report["mesh"]["failing"] and report["elements_groups"] == "ok"
                                    and report["measure"] == "ok" and all(v != "differ" for v in exports.values()))
            record["models"] += 1
            record["shape_bytes_apart"] += report.get("shape_bytes_apart", 0)
            record["other_triangles"] += report["mesh"]["other_triangles"]
            record["exports_same_shape"] += sum(v == "same shape" for v in report.get("exports", {}).values())
            if not report["ok"]:
                record["failing"].append({**report, "model": f"{kind}/{model}"})
    spreads = [spread(ref / kind, out / kind) for kind in ("xbf", "step")]
    worst = max(spreads, key=lambda s: s.largest)
    record["largest_relative"] = worst.largest
    record["largest_where"] = worst.where
    record["numbers"] = sum(s.numbers for s in spreads)
    record["ok"] = not record["failing"]
    return record


def size(n: int) -> str:
    return f"{n / 1e6:.1f} MB"


def summary(folder: Path, reference: str) -> str:
    """One row a wheel: FOLDER/<target>/wheel.json (the wheel's record, its library's inside) and, for each target
    but the reference, compare.json."""
    rows = [f"| Target | Wheel | Size | Library | Exports | Needs | Against {reference} |", "|---|---|---|---|---|---|---|"]
    for path in sorted(folder.glob("*/wheel.json")):
        target = path.parent.name.removeprefix("libcad-answers-")
        built = json.loads(path.read_text())
        lib = built["library"]
        compared = path.parent / "compare.json"
        if lib is None:
            rows.append(f"| {target} | `{built['wheel']}` | {size(built['bytes'])} | none | | | the modules alone "
                        f"({', '.join(built['modules'])}): {'checked' if built['ok'] else 'FAILS'} |")
            continue
        if target == reference:
            verdict = "the reference"
        elif compared.is_file():
            c = json.loads(compared.read_text())
            verdict = (f"{'within the bars' if c['ok'] else 'FAILS: ' + ', '.join(f['model'] for f in c['failing'])} "
                       f"({c['models']} documents); largest relative difference {c['largest_relative']:.2g}"
                       f"{' at ' + c['largest_where'] if c['largest_where'] else ''}; {c['shape_bytes_apart']} STEP "
                       f"parts' shape bytes apart, {c['other_triangles']} meshes triangulated otherwise, "
                       f"{c['exports_same_shape']} exports the same shape in other bytes, {c['step_exports_apart']} STEP exports "
                       f"numbers apart by {c['step_export_largest']:.2g} at most")
        else:
            verdict = "not compared"
        detail = f", glibc {lib['glibc']}" if lib.get("glibc") else f", macOS {', '.join(lib['minos'])}" if lib.get("minos") else ""
        rows.append(f"| {target} | `{built['wheel']}` | {size(built['bytes'])} | {size(lib['bytes'])} ({lib['machine']}{detail}) "
                    f"| {lib['exports']} | {', '.join(f'`{d}`' for d in lib['dependencies'])} | {verdict} |")
    return "\n".join(rows) + "\n"


def write(record: dict, to: Path | None) -> None:
    print(json.dumps(record))
    if to:
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_text(json.dumps(record, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("library")
    one.add_argument("path", type=Path)
    one.add_argument("--record", type=Path)
    one = commands.add_parser("wheel")
    one.add_argument("path", type=Path)
    one.add_argument("--library-record", type=Path, help="a platform's wheel: its library's record (library --record)")
    one.add_argument("--record", type=Path)
    commands.add_parser("modules-only")
    one = commands.add_parser("compare")
    one.add_argument("ref", type=Path)
    one.add_argument("out", type=Path)
    one.add_argument("--record", type=Path)
    one = commands.add_parser("summary")
    one.add_argument("folder", type=Path)
    one.add_argument("--reference", required=True, help="the target the others are compared with")
    args = parser.parse_args()
    if args.command == "library":
        record = library(args.path)
    elif args.command == "wheel":
        record = wheel(args.path, json.loads(args.library_record.read_text()) if args.library_record else None)
    elif args.command == "modules-only":
        wrong = modules_only()
        for line in wrong:
            print(line, file=sys.stderr)
        print("the modules' wheel holds" if not wrong else "the modules' wheel does not hold")
        return 1 if wrong else 0
    elif args.command == "compare":
        record = compare_answers(args.ref, args.out)
    else:
        sys.stdout.write(summary(args.folder, args.reference))
        return 0
    write(record, args.record)
    for line in record.get("wrong", []):
        print(f"{args.path}: {line}", file=sys.stderr)
    for failing in record.get("failing", []):
        print(f"differs from the reference: {json.dumps(failing)[:2000]}", file=sys.stderr)
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
