"""The document types and the integrations: one table, the single source of every layer.

A **document type** is what is in a file. Each has one lowercase underscore id, the same in Python
(``cad.<id>``), the ``cad`` command (``cad <verb> FILE`` reads it from the file's suffix), the server, the
viewer and the JavaScript generated from this table (``python -m cad.registry --js``). The table maps
extensions to ids (``.step`` and ``.stp`` are both ``step``); 3MF's id is ``threemf`` because an id is a Python
name.

An **integration** is our support for one third-party tool, named for the tool's own project: one
extra (``cad[<name>]``) grouping what our code for it needs, our code for it (helpers that take its
objects, producers and operations), and a process kind. A **producer** is code that makes a document
type from some input; many integrations may produce one type, each stating which parts of the type's
content it provides. The **operations** are a closed set (``OPERATIONS``), what a document type does for a
verb: ``export``, ``snapshot`` and ``inspect``, each its verb's, and the rest named for what they do --
``dfm`` a 3D type's manufacturing check, ``interference`` a B-rep type's check that no two parts share volume,
``solve`` a B-rep type's stress study, ``ranges`` a mechanism's joint stops found from its geometry,
``validate`` a robot description's conformance check, a DXF's drawing checks and a GSL model's mesh checked against
its field.

The **verbs** are what the ``cad`` command names them by (``VERBS``): ``cad <verb> FILE``, each running the
operation the file's type has for it -- ``cad export`` a type's ``export``, ``cad inspect`` its ``inspect`` (a
robot description's, a DXF's or a GSL model's ``validate``; with ``--interference`` or ``--ranges``, those checks:
``MODES``),
``cad snapshot``, ``cad dfm`` and ``cad fea``, a B-rep type's ``solve`` (``operation_for``). KiCad's design rule
check of a board and its electrical rules check of a schematic are the kicad integration's operations, ``drc``
and ``erc`` (``cad kicad drc BOARD``), named for its tool's own checks. What is done to a file is the command's
alone: the library, which is for writing models, has no function for any of them.

``xbf`` is the engine's own document: a file, its ``.xbf``, which names it (``by_extension(".xbf")`` is
``xbf``), and, where a model built from code made it, a document the engine also holds in its memory, addressed by
the handle the model's call returns (``@xbf`` declares a model, and every model writes its
``.xbf``). ``model``, the earlier id of that document, is an alias of ``xbf`` wherever a type is looked up by id
(``ALIASES``: ``DOCUMENT_TYPES["model"]`` is ``DOCUMENT_TYPES["xbf"]``), and is listed nowhere.

A **backend** is what keeps documents and answers a page for them (``BACKENDS``): ``local``, a computer's own viewer
service, and ``hosted``, the service an account's documents are pushed to. Which types each keeps is one table
(``KEPT``), read by one function (``keeps``): every list of what a remote takes and every line that refuses what it
does not is made from it, and no type's entry says it.

Kernel-free, the standard library alone: the server imports this module, and so does every page's
build through the generated JavaScript. A producer's matcher reads a value's type names and modules,
never importing the library the value comes from.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping
from functools import cache
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

__all__ = ["ALIASES", "BACKENDS", "DOCUMENT_TYPES", "FILE_OPERATIONS", "INSTEAD", "INTEGRATIONS",
           "INTEGRATION_OPERATIONS", "KEPT", "MODES", "OPERATIONS", "PLATFORMS", "PROCESS_KINDS", "VERBS", "VIEWS",
           "DocumentTypeEntry", "Edit", "Integration", "Operation", "Probe", "Producer", "by_extension", "help_text",
           "integration_help", "integrations_of",
           "interference_check", "keeps", "manufacturing_check", "no_longer", "operation_for", "platform_of",
           "producer_for", "producers_for", "removed", "resolve", "type_of", "types_for"]

#: The operations, a closed set: what a document type does for a verb (``VERBS``) -- ``export``, ``snapshot`` and
#: ``inspect`` each its verb's, and the others named for what they do -- each a type implements where it makes
#: sense.
OPERATIONS = ("export", "snapshot", "inspect", "dfm", "interference", "solve", "ranges", "validate")
#: The verbs on a file, ``cad <verb> FILE``, each with the operations it runs, the first a
#: file's type has (``operation_for``): ``inspect`` a robot description's or a DXF's ``validate``, ``fea`` the stress
#: study.
VERBS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "export": ("export",), "inspect": ("inspect", "validate"), "snapshot": ("snapshot",), "dfm": ("dfm",),
    "fea": ("solve",)})
#: ``inspect``'s modes, each a flag of ``cad inspect`` (``--interference``, ``--ranges``), and the operation each
#: runs.
MODES: Mapping[str, str] = MappingProxyType({"interference": "interference", "ranges": "ranges"})
#: What an integration does to its tool's own files: a closed set too. ``check`` takes one file and answers
#: findings, as a type's check does (``cad.results.CheckResult``), as do ``drc`` and ``erc``, KiCad's own checks
#: of a board and of a schematic, named as KiCad names them; ``thumbnails`` writes a picture into one file as the
#: previews its printer's screen shows (the orcaslicer integration's, on a G-code).
INTEGRATION_OPERATIONS = ("check", "drc", "erc", "thumbnails")
#: The integration operations that take a file of the tool's (``cad <integration> <operation> FILE``), whose
#: suffixes the operation names (``Operation.files``), else the integration (``files``).
FILE_OPERATIONS = ("check", "drc", "erc", "thumbnails")
#: How a type is viewed: an engine document (a B-rep scene the engine serves), a triangle mesh, a 2D
#: drawing, a robot description, a plot, a field (an implicit model the page marches itself, with no mesh of it).
VIEWS = ("document", "mesh", "drawing", "robot", "plot", "field")
#: Where an integration's code runs: inside the Python process that calls it, as a separate program, or both.
PROCESS_KINDS = ("in-process", "separate", "both")
#: The platforms the server runs on, in the words an integration's ``platforms`` names them by (``platform_of``).
PLATFORMS = ("macOS arm64", "macOS x86-64", "Linux x86-64", "Linux arm64", "Windows x86-64", "Windows arm64")


def platform_of(system: str, machine: str) -> str:
    """A platform in ``PLATFORMS``' words, from ``sys.platform`` and the machine as ``platform.machine()`` (or, on
    Windows, ``PROCESSOR_ARCHITECTURE``) says it: ``("darwin", "x86_64")`` is ``macOS x86-64``. Another is said as
    given."""
    named = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}.get(system, system)
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x86-64", "amd64": "x86-64"}.get(machine.lower(), machine)
    return f"{named} {arch}"


@dataclass(frozen=True)
class Operation:
    """One operation a type implements: what it does, the integration it needs (None: our own code alone), and
    whether a program that calls it needs none of its own (``engine``: ``cad._engine.api``'s verbs, which read the
    file with libcad and run what needs the kernel in a process of the kernel's environment); else it runs in
    the calling process, with that integration."""

    name: str
    summary: str
    integration: str | None = None
    #: ``manufacturing``: the manufacturing check every 3D type shares (``cad._internal.manufacturing``).
    family: str | None = None
    engine: bool = False
    #: An integration's operation on a file: the suffixes it takes, where they are not all its integration's
    #: (``drc`` a board's, ``erc`` a schematic's); empty for one that takes them all, or no file.
    files: tuple[str, ...] = ()
    #: A manufacturing check's: what it measures of the type's file -- ``brep``, its exact geometry (every
    #: process); ``mesh``, its triangles (the processes measured from them); ``cut``, a sheet's cut file.
    measured: str | None = None


@dataclass(frozen=True)
class Probe:
    """How an external program an integration runs is found: the program, the oldest version our code
    supports, what to say when it is missing, and the variable that names it outright."""

    program: str
    minimum: str
    install_hint: str
    override: str


@dataclass(frozen=True)
class Integration:
    """Our support for one third-party tool: its extra, its process kind, the top-level modules a script
    imports it by (``modules``: a script that imports one uses the integration), the distributions its
    extra installs (``distributions``) and, for an external program, its probe."""

    name: str
    summary: str
    extra: str | None
    process: str
    probe: Probe | None = None
    #: What it does to its tool's own files (``INTEGRATION_OPERATIONS``): ``cad <integration> <operation>``, the
    #: command's alone, as a verb's are. A file of no document type (a MuJoCo
    #: model) has only these; a document type's file has its verbs, and an integration's check of it only where
    #: that check is its tool's own, by its tool's name (KiCad's ``drc`` and ``erc``). ``files`` are the suffixes
    #: its operations on a file take (``FILE_OPERATIONS``; each operation's own, ``Operation.files``, where they
    #: differ), and an integration with none of those names none.
    operations: tuple[Operation, ...] = ()
    files: tuple[str, ...] = ()
    modules: tuple[str, ...] = ()
    distributions: tuple[str, ...] = ()
    #: The distributions that ARE it (its own and the other builds of its modules), of which one a resolution
    #: pulls in through another package means the program uses it; and the package indexes and wheel folders
    #: its packages come from beside the default index (none today: a hook for packaged binaries).
    identity: tuple[str, ...] = ()
    indexes: tuple[str, ...] = ()
    find_links: tuple[str, ...] = ()
    #: The commands its extra puts in an environment (``kicad-cli``), each the tool's own command line:
    #: ``cad run <command>`` makes the integration's environment for one and runs it there, through the
    #: integration's ``_command`` module (``cad.<name>._command``), headless in private homes.
    commands: tuple[str, ...] = ()
    #: What its extra brings, in the words said as its environment is made, and about how many megabytes of
    #: wheels it downloads: PyPI's wheels for what the extra adds to the library (whose own numpy uv's cache has from
    #: the server's install), macOS arm64, Linux x86-64 and Windows x86-64, rounded to what holds on all three. A
    #: download's size, never the installed environment's, which is two to three times that.
    holds: str = ""
    download_mb: int = 0
    #: The integrations its operations need in the same environment (netgen's: a stress study reads the B-rep with
    #: the kernel, build123d's, beside the mesher), so the environment the ``cad`` command makes for it holds them too.
    alongside: tuple[str, ...] = ()
    #: What only its tool decides of the environment its extra is installed in, each empty for a tool that decides
    #: none: the one Python line its tool is built for (``python``: ``3.13``; an environment ``cad run`` makes with
    #: it is made on that line, a Python uv manages, where the engine's own is another), the platforms it is built
    #: for (``platforms``, ``PLATFORMS``' words: its extra installs nothing anywhere else, and a run there is
    #: refused by name), and the variables that name its tool's own settings folders (``homes``: a run's are
    #: private folders of the engine's, so nothing of a person's own copy of the tool loads into it).
    python: str | None = None
    platforms: tuple[str, ...] = ()
    homes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for operation in self.operations:
            if operation.name not in INTEGRATION_OPERATIONS:
                raise ValueError(f"{self.name}: {operation.name!r} is not an integration's operation "
                                 f"({', '.join(INTEGRATION_OPERATIONS)})")
        if any(operation.name in FILE_OPERATIONS for operation in self.operations) != bool(self.files):
            raise ValueError(f"{self.name}: an integration's operations on a file take its tool's own files, and one "
                             "with neither names neither")

    @property
    def operation_names(self) -> tuple[str, ...]:
        return tuple(operation.name for operation in self.operations)

    def operation(self, name: str) -> Operation | None:
        return next((operation for operation in self.operations if operation.name == name), None)

    def files_of(self, name: str) -> tuple[str, ...]:
        """The suffixes its operation ``name`` takes: the operation's own, else the integration's."""
        found = self.operation(name)
        return (found.files if found is not None and found.files else self.files) if found is not None else ()


@dataclass(frozen=True)
class Producer:
    """Code that makes ``document_type`` from a value ``matcher`` accepts: the integration it belongs to,
    the values it takes (``accepts``, in words), the code that writes the file (``writer``), and the parts
    of the type's content it provides. A producer regenerates its file from code: the type's decorator is
    the engine's (``cad._engine.model``), the function a model, and its result is checked against the matchers
    when it is built."""

    document_type: str
    integration: str
    accepts: str
    matcher: Callable[[Any], bool] = field(compare=False, repr=False)
    writer: str
    provides: tuple[str, ...]


@dataclass(frozen=True)
class Edit:
    """How a file of a type is changed in place, in the caller's process, rather than made by a producer: the
    function that opens it for a ``with`` block (``<type>.edit``), the integration it runs, the word for what it
    opens, what the block is handed, in words, and the parts of the type's content it can change."""

    integration: str
    noun: str
    hands: str
    changes: tuple[str, ...]


@dataclass(frozen=True)
class DocumentTypeEntry:
    """One document type: its id, its name as people write it, its extensions (the first the one a
    written file takes), its MIME type (the one IANA's registry of media types lists for the format where it lists
    one, else the plain type of what the file is: bytes, XML or text; a file of the type is sent as it, a
    document's own and an export written as the type alike), how it is viewed, the content it carries,
    its operations, whether it has a decorator (``@<id>("out.<ext>")``) and a reader (``<id>.read``), and
    whether its file is a model's own document (``held``: ``xbf``'s alone), which every run of the model writes and
    which is the build a live worker holds while that file is the one the build wrote.

    ``wire`` is the spelling the protocols carry for it -- the HTTP API's document kinds (a document's read, a
    row of the home) and the analytics schemas -- which is the id but for ``threemf``, whose protocols say ``3mf``:
    a released receiver reads them."""

    id: str
    title: str
    summary: str
    extensions: tuple[str, ...]
    mime: str
    view: str
    content: tuple[str, ...]
    operations: tuple[Operation, ...]
    decorator: bool = False
    reader: bool = False
    #: The integration its reader needs in the process that calls it (None: our own code alone): a STEP's,
    #: an xbf's and an STL's read hands a model build123d's objects, through the kernel memo.
    reader_integration: str | None = None
    wire: str = ""
    #: How a file of it is changed in place (``<id>.edit``, a ``with`` block), where it can be: a KiCad board's
    #: and schematic's, through KiCad's IPC API. None for a type whose files are made or authored alone.
    edit: Edit | None = None
    #: Its file is a model's own document, written by every run of the model: ``xbf``'s alone.
    held: bool = False
    #: What does what cad does of its files -- the files a page reads of one, its picture, what it is exported as --:
    #: the class that implements the one interface of the commands' side for it (``cad._documents.Type``), as
    #: ``module:Class``. A name, never an import: this table stays the standard library alone, and
    #: ``cad._documents.of`` finds it.
    implementation: str = ""
    #: A file of it in a line's words, with its article: ``a STEP``, ``a KiCad board``.
    noun: str = ""

    def __post_init__(self) -> None:
        if not self.id.isidentifier() or self.id != self.id.lower():
            raise ValueError(f"a document type's id is a lowercase Python name, not {self.id!r}")
        if self.view not in VIEWS:
            raise ValueError(f"{self.id}: view {self.view!r} is not one of {', '.join(VIEWS)}")
        for operation in self.operations:
            if operation.name not in OPERATIONS:
                raise ValueError(f"{self.id}: {operation.name!r} is not an operation ({', '.join(OPERATIONS)})")
        if self.reader_integration is not None and not self.reader:
            raise ValueError(f"{self.id}: a reader_integration with no reader")
        module, _, name = self.implementation.partition(":")
        if not module or not name.isidentifier():
            raise ValueError(f"{self.id}: its implementation is named module:Class, not {self.implementation!r}")
        if not self.noun:
            raise ValueError(f"{self.id}: a type has a noun, a file of it in a line's words")

        if not self.wire:
            object.__setattr__(self, "wire", self.id)

    @property
    def suffix(self) -> str:
        """The extension a file of this type is written with (``xbf``'s: ``.xbf``)."""
        return self.extensions[0] if self.extensions else ""

    def operation(self, name: str) -> Operation | None:
        return next((operation for operation in self.operations if operation.name == name), None)

    @property
    def operation_names(self) -> tuple[str, ...]:
        """Its operations, in the fixed order of ``OPERATIONS``."""
        mine = {operation.name for operation in self.operations}
        return tuple(name for name in OPERATIONS if name in mine)


_KERNEL = "build123d"

_EXPORT_DOCUMENT = Operation("export", "write the document to other files, each kind by its suffix "
                                       "(.step, .glb, .stl, .3mf, .dxf, .xbf, .xml (MJCF, its meshes beside it), "
                                       ".urdf (its meshes beside it)); "
                                       "--tolerance and --angle mesh a .glb, an .stl or a .3mf finer", _KERNEL,
                                       engine=True)
_EXPORT_MESH = Operation("export", "write the mesh to the other mesh kinds (.glb, .stl, .3mf)", engine=True)
_SNAPSHOT = Operation("snapshot", "draw it as the viewer does, into a PNG", _KERNEL, engine=True)
_INSPECT_DOCUMENT = Operation("inspect", "what the document holds, then its build closure; with a ref, what one "
                                         "element or part is and what made it", _KERNEL, engine=True)
_INSPECT_GLB = Operation("inspect", "its nodes, meshes and animations", _KERNEL, engine=True)
# The manufacturing check every 3D type shares (``cad._internal.manufacturing``): exact geometry measured on
# its B-rep by the build123d integration, a mesh by the trimesh integration; a DXF checked as a cut file.
_DFM_SUMMARY = ("check it can be made: CNC machining (--process cnc), sheet metal (sheet), injection molding "
                  "(molding) or 3D printing (printing), measured and judged against general, cited rules")
_DFM_EXACT = Operation("dfm", _DFM_SUMMARY + ", each finding at a face's or an edge's ref", "build123d",
                       "manufacturing", measured="brep")
_DFM_MESH = Operation("dfm", "check it can be 3D printed (--process printing), measured as a mesh and judged "
                                 "against general, cited rules", "trimesh", "manufacturing", measured="mesh")
_DFM_CUT = Operation("dfm", "check it as a sheet's cut file (--process sheet): closed contours, nothing cut "
                                "twice, features against the kerf and the thickness, the sheet's size", "build123d",
                       "manufacturing", measured="cut")

# The interference check a B-rep type shares (``cad._internal.interference``): measured from the file in a process
# of the kernel's environment, every pair of parts whose boxes meet, on their own solids.
_INTERFERENCE = Operation("interference", "which parts share volume, as built and at each pose asked (--pose: a "
                                          "mechanism state, a configuration sequence at a time, or joint values; "
                                          "--sweep: a joint or a coupling a step at a time): a "
                                          "pair with air between its parts ruled out on their meshes, every other "
                                          "measured exactly on the parts' own solids, the fits named on purpose "
                                          "(--fit A B) listed apart, and each pair it could not measure said",
                          _KERNEL, engine=True)

# The stress study a B-rep type shares (``cad._internal.fea``): the kernel reads the part, netgen meshes it, CalculiX
# solves it. A mesh type has no faces a study can hold or load by, so it has none.
_SOLVE = Operation("solve", "a linear static stress study of a part or a bonded assembly: with --study and --out DIR, "
                            "the solve, its results written into DIR (result.json, result.glb, result.vtu, stress.png, "
                            "displacement.png), each part's peak stress and safety factor, and a part that yields "
                            "failing it; with no --study, the parts, the pairs that touch and a part's faces a study "
                            "names", "calculix")

# The joint stops a document with a mechanism shares (``cad._internal.ranges``): each joint swept alone against its
# parts' surfaces, read and meshed by the kernel. A mesh holds no mechanism, so it has none.
_RANGES = Operation("ranges", "each joint's stops found from the geometry: the joint turned or slid alone, a step at a "
                              "time each way, until its parts meet another part; the stops and which parts meet, "
                              "nothing written", _KERNEL)

# What a STEP holds of a document, and what only the engine's own document holds beside it: the kernel reads
# AP242's kinematics and has no writer for them, so a STEP, posed or not, is placements only.
_STEP_CONTENT = ("geometry", "assembly", "names", "colours", "materials", "element names")
_DOCUMENT_CONTENT = (*_STEP_CONTENT, "mechanism", "configuration sequences")

# The implementations of the commands' side's one interface (``cad._documents.Type``), one a family of types that
# behave alike, each by its name.

_TYPES = (
    DocumentTypeEntry(
        "xbf", "XBF", "the engine's own document, an XCAF document as BinXCAF with its build closure, saved as a "
                      "file, its .xbf: every model built from code writes one, and holds it in the engine's memory "
                      "too, addressed by that .xbf (cad build SCRIPT.py::MODEL prints it) or the handle its call returns",
        (".xbf",), "application/octet-stream", "document", (*_DOCUMENT_CONTENT, "animations", "build closure", "parameters"),
        (_EXPORT_DOCUMENT, _SNAPSHOT, _INSPECT_DOCUMENT, _DFM_EXACT, _INTERFERENCE, _SOLVE, _RANGES), decorator=True,
        # ``xbf.read``: the reader of the .xbf a model is saved as.
        reader=True, reader_integration=_KERNEL, held=True, implementation="cad._documents.kernel:Model",
        noun="a model"),
    DocumentTypeEntry(
        "step", "STEP", "an ISO 10303 (AP242) exchange file of exact geometry", (".step", ".stp"),
        "model/step", "document", _STEP_CONTENT,
        (_EXPORT_DOCUMENT, _SNAPSHOT, _INSPECT_DOCUMENT, _DFM_EXACT, _INTERFERENCE, _SOLVE, _RANGES), decorator=True, reader=True,
        reader_integration=_KERNEL, implementation="cad._documents.kernel:Kernel", noun="a STEP"),
    DocumentTypeEntry(
        "stl", "STL", "a binary STL of one triangle mesh", (".stl",), "model/stl", "mesh", ("triangles",),
        (_EXPORT_MESH, _SNAPSHOT, _DFM_MESH), decorator=True, reader=True, reader_integration=_KERNEL,
        implementation="cad._documents.mesh:Stl", noun="an STL"),
    DocumentTypeEntry(
        "glb", "GLB", "a binary glTF scene of triangle meshes", (".glb",), "model/gltf-binary", "mesh",
        ("triangles", "assembly", "names", "colours", "materials", "animations"),
        (_EXPORT_MESH, _SNAPSHOT, _INSPECT_GLB, _DFM_MESH), decorator=True, implementation="cad._documents.mesh:Glb",
        noun="a GLB"),
    DocumentTypeEntry(
        "threemf", "3MF", "a 3D Manufacturing Format package of triangle meshes", (".3mf",), "model/3mf", "mesh",
        ("triangles", "assembly", "names", "colours", "materials"),
        (_EXPORT_MESH, _SNAPSHOT, _DFM_MESH), decorator=True, wire="3mf",
        implementation="cad._documents.mesh:MeshFile", noun="a 3MF"),
    DocumentTypeEntry(
        "dxf", "DXF", "a 2D drawing of a planar document", (".dxf",), "image/vnd.dxf", "drawing",
        ("2D geometry", "layers"),
        (Operation("validate", "check it as a drawing: its units set, nothing of no length or drawn twice, every "
                               "cut profile closed", _KERNEL), _SNAPSHOT, _DFM_CUT), decorator=True,
        implementation="cad._documents.drawing:Drawing", noun="a DXF"),
    DocumentTypeEntry(
        "urdf", "URDF", "a robot description (ROS's Unified Robot Description Format)", (".urdf",),
        "application/xml; charset=utf-8", "robot", ("links", "joints", "inertials", "mesh references"),
        (Operation("validate", "check it for conformance: structure, joints, inertials, mesh references"), _SNAPSHOT),
        implementation="cad._documents.robot:Urdf", noun="a URDF"),
    DocumentTypeEntry(
        "srdf", "SRDF", "a MoveIt semantic robot description, read against its URDF", (".srdf",),
        "application/xml; charset=utf-8", "robot",
        ("planning groups", "end effectors", "group states", "disabled collision pairs", "virtual joints"),
        (Operation("validate", "check it against its URDF: every name, chain, state and disabled pair"), _SNAPSHOT),
        implementation="cad._documents.robot:Srdf", noun="an SRDF"),
    DocumentTypeEntry(
        "kicad_pcb", "KiCad PCB", "a KiCad printed circuit board, read with the .kicad_pro beside it", (".kicad_pcb",),
        "text/plain; charset=utf-8", "plot",
        ("board outline", "layers", "footprints", "pads", "nets", "tracks", "vias", "zones", "design rules"),
        (Operation("export", "write its fabrication and 3D outputs with KiCad: a .step, .glb, .dxf (its outline), .xml "
                             "(IPC-2581) or .csv (--as pos or bom); its gerbers, drill, odb or pdf into a folder or a "
                             ".zip, --as naming which", "kicad"),),
        edit=Edit("kicad", "board", "the open board, through KiCad's IPC API (kicode's KiPy)",
                  ("board outline", "layers", "footprints", "pads", "nets", "tracks", "vias", "zones", "design rules")),
        implementation="cad._documents.kicad:Board", noun="a KiCad board"),
    DocumentTypeEntry(
        "kicad_sch", "KiCad schematic", "a KiCad schematic, read with every sheet of its project's hierarchy",
        (".kicad_sch",), "text/plain; charset=utf-8", "plot",
        ("sheets", "symbols", "pins", "fields", "wires", "buses", "labels", "junctions", "no-connects", "nets"),
        (Operation("export", "write it with KiCad: a .pdf of every sheet, its .net netlist or a .csv BOM; an SVG a "
                             "sheet into a folder or a .zip", "kicad"),),
        edit=Edit("kicad", "schematic", "the open schematic, its project's symbol libraries loaded, through KiCad's IPC API "
                           "(kicode's KiPy)",
                  ("sheets", "symbols", "pins", "fields", "wires", "buses", "labels", "junctions", "no-connects", "nets")),
        implementation="cad._documents.kicad:Schematic", noun="a KiCad schematic"),
    # An implicit model: a field, negative inside, which the page draws by marching it and which is meshed only
    # when a file of triangles is wanted. Authored as text, compiled, queried and meshed by the omega integration's
    # gsl (``cad.omega``).
    DocumentTypeEntry(
        "gsl", "GSL", "an implicit (signed-distance) model in GSL, omega-core's language: a field, drawn as it is "
                      "and meshed on request", (".gsl",), "text/plain; charset=utf-8", "field",
        ("field", "bodies", "sliders"),
        (Operation("validate", "mesh it with gsl and check the mesh against the field: it compiles, it is closed and "
                               "manifold, it points outward, it stops short of the @scene box, and its volume is "
                               "the field's", "omega"),
         Operation("export", "write its mesh as a GLB, an STL or a 3MF, with values for its names: the mesh validate "
                             "checks, written only once it has passed, and kept, so the same model and values are "
                             "meshed once", "omega"),
         Operation("snapshot", "draw its checked mesh, as a GLB's still is drawn, into a PNG", "omega")),
        implementation="cad._documents.gsl:Gsl", noun="a GSL model"),
)

#: The other ids of a type, each the type it names: ``model``, the earlier id of the ``.xbf`` document, is ``xbf``'s.
#: Every lookup of a type by its id takes one (``DOCUMENT_TYPES["model"]``, ``resolve("model")``);
#: no listing shows one.
ALIASES: Mapping[str, str] = MappingProxyType({"model": "xbf"})


def resolve(document_type: str) -> str:
    """A type's id: an alias (``ALIASES``) is the type it names, any other as given."""
    return ALIASES.get(document_type, document_type)


class _Types(Mapping):
    """The document types by id, in the table's order: an alias (``ALIASES``) is looked up as the type it
    names, and listed nowhere -- not in iteration, ``keys``, ``values``, ``items`` or ``len``."""

    def __init__(self, entries: tuple[DocumentTypeEntry, ...]) -> None:
        self._entries = {entry.id: entry for entry in entries}

    def __getitem__(self, key: str) -> DocumentTypeEntry:
        return self._entries[resolve(key)]

    def __iter__(self) -> Any:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __repr__(self) -> str:
        return f"DOCUMENT_TYPES({', '.join(self._entries)})"


#: Every document type, by id, in the table's order (an alias looked up as its type: ``ALIASES``).
DOCUMENT_TYPES: Mapping[str, DocumentTypeEntry] = _Types(_TYPES)

#: The backends: what keeps documents and answers a page for them. ``local`` is a computer's own viewer service,
#: ``hosted`` the service an account's documents are pushed to.
BACKENDS = ("local", "hosted")

#: The document types each backend keeps, by their ids: the one place that says it. A computer's own keeps a file of
#: every type; the hosted service keeps the six a page draws from the file alone and its reader, and a robot
#: description, a KiCad file and a GSL model stay on the computer. Every list of what a remote takes, and every line
#: that refuses what it does not, is read from this (``keeps``).
KEPT: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "local": tuple(entry.id for entry in _TYPES),
    "hosted": ("xbf", "step", "stl", "threemf", "glb", "dxf"),
})
if set(KEPT) != set(BACKENDS) or any(kept not in DOCUMENT_TYPES for row in KEPT.values() for kept in row):
    raise RuntimeError("KEPT names each backend, and document types alone")


def keeps(backend: str, document_type: str) -> bool:
    """Whether ``backend`` (``BACKENDS``) keeps documents of ``document_type`` (its id, or an alias of it): ``KEPT``,
    read. A ``ValueError`` for what is no backend; False for what is no type."""
    if backend not in KEPT:
        raise ValueError(f"{backend!r} is no backend: one of {', '.join(BACKENDS)}")
    return resolve(document_type) in KEPT[backend]


#: Every integration, by name.
INTEGRATIONS: Mapping[str, Integration] = MappingProxyType({
    "build123d": Integration(
        "build123d", "build123d and the OCCT kernel under it (OCP): model code builds with it, and the engine "
                     "makes, reads, writes and draws documents with it", extra="build123d", process="in-process",
        # bd_materials too: the materials a model gives its parts, which a script may import before build123d.
        modules=("build123d", "OCP", "bd_materials"),
        distributions=("build123d", "cadquery-ocp-novtk", "bd_materials", "threejs-materials", "matplotlib", "shapely",
                       "ezdxf", "pillow", "scipy"),
        identity=("build123d", "cadquery-ocp", "cadquery-ocp-novtk", "cadquery-ocp-proxy"),
        holds="the CAD kernel", download_mb=240),
    "kicad": Integration(
        "kicad", "KiCad's command line, kicad-cli, and its IPC API, both kicode's: a board's design rule check and "
                 "its fabrication exports run kicad-cli, headless, and an edit of a board or a schematic goes "
                 "through the API",
        extra="kicad", process="separate",
        # kicad-cli is kicode's (the extra's), or the one CAD_KICAD_CLI names: a check or an export runs 9 or
        # newer, an edit (kicad_pcb.edit, kicad_sch.edit) needs its headless api-server (kicode's has it; another's
        # is asked, cad.kicad._program.check_api_server, before it starts). A person's own KiCad is never run.
        probe=Probe("kicad-cli", "9.0", "kicad-cli comes with cad's kicad integration, cad[kicad] (kicode), which the "
                                        "cad command installs on first need (a script run with cad run: name "
                                        "cad[kicad] in its header); or set CAD_KICAD_CLI to a kicad-cli of "
                                        "KiCad 9 or newer (a nightly's, 10.99, for kicad_pcb.edit and kicad_sch.edit)",
                    "CAD_KICAD_CLI"),
        operations=(Operation("drc", "KiCad's design rule check of a board: errors and unconnected items fail it, "
                                     "warnings are said", "kicad", files=(".kicad_pcb",)),
                    Operation("erc", "KiCad's electrical rules check of a schematic: errors fail it, warnings are said",
                              "kicad", files=(".kicad_sch",))),
        files=(".kicad_pcb", ".kicad_sch"),
        modules=("kicode",), distributions=("kicode",),
        identity=("kicode", "kicode-pcb", "kicode-sch"), commands=("kicad-cli",),
        holds="KiCad's kicad-cli", download_mb=100),
    "trimesh": Integration(
        "trimesh", "trimesh, the triangle-mesh library: a mesh's manufacturing check measures it with trimesh for "
                   "3D printing -- its walls, overhangs and support; every other process is judged on exact "
                   "geometry", extra="trimesh", process="in-process",
        modules=("trimesh",), distributions=("trimesh", "rtree", "scipy", "networkx", "shapely"), identity=("trimesh",),
        holds="trimesh", download_mb=40),
    "mujoco": Integration(
        "mujoco", "MuJoCo, the physics engine, as its headless core (mujoco-core: the compiler and the bindings, no "
                  "renderer) and MuJoCo Studio's web viewer: cad.mujoco makes a document a mujoco.MjSpec, chooses "
                  "a part's collision on it and saves it; `cad mujoco check robot.xml` compiles a MuJoCo model "
                  "with the core, so what MuJoCo refuses is a finding with MuJoCo's own words; and `cad run "
                  "mujoco-studio --model scene.xml` serves the model in Studio for the person to open in a browser",
        extra="mujoco",
        operations=(Operation("check", "compile a MuJoCo model (an MJCF) with MuJoCo and check it: what MuJoCo "
                                       "refuses or warns of, the model-health checks, what collides as what, and "
                                       "the contact excludes", "mujoco"),),
        files=(".xml", ".mjcf"),
        process="in-process", modules=("mujoco",), distributions=("mujoco-core", "mujoco-studio"),
        identity=("mujoco", "mujoco-core", "mujoco-studio"), commands=("mujoco-studio",),
        holds="MuJoCo's headless core and MuJoCo Studio", download_mb=20),
    "coacd": Integration(
        "coacd", "CoACD, the approximate convex decomposition of a triangle mesh: cad.mujoco.decompose makes a part "
                 "of a MuJoCo function's spec collide as the convex hulls CoACD cuts its mesh into, its "
                 "visual whole, always in a process of its own (its TBB and the kernel's cannot share one), the "
                 "hulls kept in the engine's cache by the mesh's digest",
        extra="coacd", process="separate",
        modules=("coacd",), distributions=("coacd",), identity=("coacd",),
        holds="CoACD's convex decomposition", download_mb=4),
    "netgen": Integration(
        "netgen", "netgen, the tetrahedral mesher: a stress study (solve) meshes a part's own faces with it, curved "
                  "second-order elements, every face kept under its ref, always in a process of its own (its "
                  "OpenCascade and the kernel's cannot share one)",
        extra="netgen", process="separate",
        modules=("netgen",), distributions=("netgen-mesher",), identity=("netgen-mesher",),
        holds="the netgen mesher", download_mb=11),
    "calculix": Integration(
        "calculix", "CalculiX's solver, ccx, as the cad-ccx package carries it: a stress study (solve) writes its input, "
                    "runs it headless on one thread in a private folder, and reads its answer",
        extra="calculix", process="separate",
        # ccx is the cad-ccx package's (the extra's), or the one CAD_CCX names; a person's own CalculiX is never run.
        probe=Probe("ccx", "2.20", "ccx comes with cad's calculix integration, cad[calculix] (the cad-ccx package), which "
                                   "the cad command installs on first need (a script run with cad run: name "
                                   "cad[calculix] in its header); or set CAD_CCX to a ccx of CalculiX 2.20 or newer",
                    "CAD_CCX"),
        modules=("cad_ccx",), distributions=("cad-ccx",), identity=("cad-ccx",), commands=("ccx",),
        # A study reads the B-rep with the kernel and meshes it with netgen before CalculiX solves it.
        alongside=("build123d", "netgen"),
        holds="CalculiX's ccx solver", download_mb=13),
    "omega": Integration(
        "omega", "omega-core's gsl, the compiler and mesher of GSL, Gradient Control Laboratories' language for implicit "
                 "(signed-distance) models, and its client for the field's queries: `cad run gsl ...` is gsl as it "
                 "is, and what the cad command does to a GSL model (`cad inspect`, `cad export`, `cad snapshot`) "
                 "runs it",
        extra="omega", process="separate",
        # gsl is the omega-core wheel's (the extra's), or the one CAD_GSL names; one on PATH is never run.
        probe=Probe("gsl", "0.2.0", "gsl comes with cad's omega integration, cad[omega] (the omega-core wheel, macOS "
                                    "and Linux), which the cad command installs on first need (a script run with cad "
                                    "run: name cad[omega] in its header); or set CAD_GSL to a gsl of omega-core 0.2.0 "
                                    "or newer", "CAD_GSL"),
        modules=("omega_core",), distributions=("omega-core",), identity=("omega-core",), commands=("gsl",),
        # omega-core publishes wheels for macOS (arm64, x86-64) and Linux with glibc (x86-64, arm64) alone.
        platforms=("macOS arm64", "macOS x86-64", "Linux x86-64", "Linux arm64"),
        holds="omega's gsl compiler and mesher", download_mb=44),
    "blender": Integration(
        "blender", "Blender as a Python module, bpy (the Blender Foundation's wheel): a script loads the GLB cad "
                   "exports into Blender's scene, every part where the file places it and each clip playable alone "
                   "(cad.blender.load), then frames, lights and renders it with bpy itself",
        extra="blender", process="in-process", modules=("bpy",), distributions=("bpy",), identity=("bpy",),
        # bpy 5.2.3 is ``Requires-Python ==3.13.*``, cp313 wheels alone, and none for Intel Macs or Linux arm64: the
        # extra's markers say the same (packages/cad/pyproject.toml), and a test holds the two together.
        python="3.13", platforms=("macOS arm64", "Linux x86-64", "Windows x86-64", "Windows arm64"),
        # Blender's own folders for a person's preferences, add-ons, extensions and data, which bpy reads as the app
        # does: a run's are private, so a person's Blender settings and add-ons never load into it.
        homes=("BLENDER_USER_RESOURCES", "BLENDER_USER_CONFIG", "BLENDER_USER_SCRIPTS", "BLENDER_USER_DATAFILES",
               "BLENDER_USER_EXTENSIONS"),
        # PyPI's wheels with what they need: 262 MB on macOS arm64, 356 on Windows x86-64, 429 on Linux x86-64.
        holds="Blender as a Python module", download_mb=430),
    "orcaslicer": Integration(
        "orcaslicer", "OrcaSlicer, the slicer, whose command line writes a G-code with no picture for the printer's "
                      "screen: `cad orcaslicer thumbnails plate_1.gcode --image part.png` writes a picture into it as "
                      "the thumbnails its printer profile asks for, as OrcaSlicer's app does",
        # The person's own OrcaSlicer: our code never runs it (so no probe), and writes into its G-code with the
        # standard library and Pillow, cad's own dependency (so no extra), in the process that calls it.
        extra=None, process="in-process", files=(".gcode",),
        operations=(Operation("thumbnails", "write the thumbnails a printer's screen shows into a G-code: a "
                                            "picture, at the sizes and in the formats its thumbnails setting names",
                              "orcaslicer"),)),
})

_BY_EXTENSION = MappingProxyType({extension: entry for entry in _TYPES for extension in entry.extensions})


def integrations_of(modules: Any) -> tuple[str, ...]:
    """The integrations a script uses, by the top-level modules it imports (``Integration.modules``)."""
    roots = {str(module).split(".")[0] for module in modules}
    return tuple(name for name, integration in INTEGRATIONS.items() if roots & set(integration.modules))


def by_extension(extension: str) -> DocumentTypeEntry | None:
    """The type a file extension names (``".stp"`` -> ``step``), case-insensitively; None for none."""
    extension = str(extension or "").lower()
    return _BY_EXTENSION.get(extension if extension.startswith(".") else "." + extension)


def type_of(path: Any) -> DocumentTypeEntry | None:
    """The type of the file at ``path``, by its extension; None for a file of no type."""
    import os

    name = os.path.basename(os.fspath(path)) if path is not None else ""
    dot = name.rfind(".")
    return by_extension(name[dot:]) if dot > 0 else None


def operation_for(verb: str, document_type: str, mode: str | None = None) -> str | None:
    """The operation ``cad <verb> FILE`` (``cad.<verb>``) runs of a file of ``document_type`` -- with ``mode``,
    ``inspect``'s check of that name (``MODES``) --, or None where the type has none."""
    entry = DOCUMENT_TYPES[document_type]
    names = (MODES[mode],) if mode is not None else VERBS[verb]
    return next((name for name in names if name in entry.operation_names), None)


# How a KiCad board or schematic is read since cad reads none for a script (0.12): KiPy, inside the file's edit.
_KIPY = {"kicad_pcb": "a board is read through KiPy inside its edit (with kicad_pcb.edit(path) as board:)",
         "kicad_sch": "a schematic is read through KiPy inside its edit (with kicad_sch.edit(path) as schematic:)"}
#: What does now what cad did of a type's files until 0.12, by type and by what it did -- a verb (``snapshot``,
#: ``inspect``) or a name of the type's package (``read``) --, in words: KiCad's own plots and reports, run by its
#: kicad-cli (``cad run kicad-cli``), and KiPy inside the file's edit. Each is answered in one line wherever it is
#: asked, nothing run (``removed``): the command, the engine's snapshot, the type's package.
INSTEAD: Mapping[str, Mapping[str, str]] = MappingProxyType({
    "kicad_pcb": MappingProxyType({
        "snapshot": "KiCad's own plot of a board is cad run kicad-cli pcb export png ...",
        "inspect": f"KiCad's own summary of a board is cad run kicad-cli pcb export stats ..., and {_KIPY['kicad_pcb']}",
        "read": _KIPY["kicad_pcb"]}),
    "kicad_sch": MappingProxyType({
        "snapshot": "KiCad's own plot of a schematic is cad run kicad-cli sch export png ...",
        "inspect": _KIPY["kicad_sch"],
        "read": _KIPY["kicad_sch"]}),
})
# What each verb did of a file, which ``INSTEAD`` says what does now.
_DID = {"snapshot": "draws", "inspect": "reads"}


def no_longer(verb: str, document_type: str) -> str | None:
    """``no longer draws a board``: what cad does no more of a file of ``document_type`` with ``verb`` (``INSTEAD``);
    None where it still does, or never did."""
    entry = DOCUMENT_TYPES[document_type]
    if verb not in _DID or verb not in INSTEAD.get(entry.id, {}):
        return None
    return f"no longer {_DID[verb]} a {entry.edit.noun if entry.edit else entry.title}"


def removed(verb: str, document_type: str, source: str, spelled: str) -> str | None:
    """The one line that refuses ``verb`` of ``source``, a file of ``document_type``, as ``spelled`` asks it (``cad
    snapshot``): what cad does no more of it (``no_longer``), since when, and what does it now
    (``INSTEAD``); None where the verb is no such one of the type."""
    said = no_longer(verb, document_type)
    if said is None:
        return None
    entry = DOCUMENT_TYPES[document_type]
    return f"{source} is a {entry.id}: {spelled} {said} (removed in 0.12); {INSTEAD[entry.id][verb]}"


def types_for(verb: str, mode: str | None = None) -> tuple[str, ...]:
    """The document types ``cad <verb>`` takes a file of (with ``mode``, ``inspect``'s check of that name), in
    the table's order."""
    return tuple(entry.id for entry in _TYPES if operation_for(verb, entry.id, mode) is not None)


@cache
def _producers() -> tuple[Producer, ...]:
    # Each integration registers the producers it has; this is the one place they are gathered.
    from cad.build123d._producers import PRODUCERS as build123d

    return build123d


def manufacturing_check() -> Any:
    """The integration module that measures a manufacturing check of a document the engine holds, for the
    engine's worker: build123d's (``held``). As
    with the producers, the one place the engine reaches an integration, and each integration names its own
    (``_producers``); it loads only for a check."""
    from cad.build123d._producers import manufacturing_check as named

    return named()


def interference_check() -> Any:
    """The integration module that measures an interference check of a document the engine holds, for the
    engine's worker: build123d's (``held``), reached as ``manufacturing_check`` is and loaded only for one."""
    from cad.build123d._producers import interference_check as named

    return named()


def producers_for(document_type: str) -> tuple[Producer, ...]:
    """The producers of one type, every integration's (an alias's: its type's, ``ALIASES``)."""
    document_type = resolve(document_type)
    return tuple(producer for producer in _producers() if producer.document_type == document_type)


def producer_for(document_type: str, value: Any, *, where: str = "a model") -> Producer:
    """The one producer that makes ``document_type`` of ``value``; a ``TypeError`` naming what the type
    takes, and the integration that would take more, for a value none takes. Two producers taking one
    value is the registry's error, said as one."""
    found = [producer for producer in producers_for(document_type) if producer.matcher(value)]
    if len(found) == 1:
        return found[0]
    if len(found) > 1:
        raise RuntimeError(f"{document_type}: {len(found)} producers take {type(value).__name__} "
                           f"({', '.join(producer.integration for producer in found)}): exactly one may")
    accepted = sorted({producer.accepts for producer in producers_for(document_type)})
    origin = str(type(value).__module__).split(".")[0]
    if origin in INTEGRATIONS:
        more = f"the {origin} integration has no producer of {document_type} from {type(value).__name__}"
    elif origin in ("builtins", "", "__main__", "cad"):
        more = f"integrations: {', '.join(INTEGRATIONS)}"
    else:
        more = f"there is no {origin} integration: one would add a producer of it"
    takes = " or ".join(accepted) if accepted else "nothing: no producer is registered"
    raise TypeError(f"{where} returned {type(value).__name__}; a {document_type} document is made of {takes} "
                    f"({more})")


def help_text(document_type: str) -> str:
    """A type's help, worked out from this table: what it is, the content it carries, its operations and
    what writes it."""
    entry = DOCUMENT_TYPES[document_type]
    lines = [f"{entry.id}: {entry.summary}" + (f" ({', '.join(entry.extensions)})" if entry.extensions else ""),
             f"carries: {', '.join(entry.content)}"]
    lines.append("operations:")
    width = max((len(operation.name) for operation in entry.operations), default=0)
    for name in entry.operation_names:
        operation = entry.operation(name)
        assert operation is not None
        needs = f" [{operation.integration}]" if operation.integration else ""
        lines.append(f"  {name.ljust(width)}  {operation.summary}{needs}")
    producers = producers_for(entry.id)
    if entry.edit is not None:
        lines.append("written by:")
        lines.append(f"  with {entry.id}.edit(\"{entry.edit.noun}{entry.suffix}\") as {entry.edit.noun}: {entry.edit.hands}, "
                     f"changed in place, saved at the block's end when changed ({entry.edit.integration}: "
                     f"{', '.join(entry.edit.changes)})")
    elif producers and entry.held:
        lines.append("made by:")
        for producer in producers:
            lines.append(f"  @{entry.id} on a function returning {producer.accepts.removesuffix(' a model returns')}, "
                         f"its {entry.suffix} written by every run ({producer.integration}: {', '.join(producer.provides)})")
    elif producers:
        lines.append("written by:")
        for producer in producers:
            lines.append(f"  @{entry.id}(\"out{entry.suffix}\") of {producer.accepts} "
                         f"({producer.integration}: {', '.join(producer.provides)})")
    else:
        lines.append("written by: no producer; a file of it is authored")
    return "\n".join(lines)


def integration_help(name: str) -> str:
    """An integration's help, worked out from this table: what it is, its extra, and its operations on its
    tool's own files (none for an integration whose files are all document types)."""
    entry = INTEGRATIONS[name]
    lines = [f"{entry.name}: {entry.summary}",
             "extra: " + (f"cad[{entry.extra}]" if entry.extra else "none (a program the person installs)")]
    if entry.operations:
        lines.append(f"operations (on {', '.join(entry.files)}):" if entry.files else "operations:")
        width = max(len(operation.name) for operation in entry.operations)
        lines.extend(f"  {operation.name.ljust(width)}  {operation.summary}"
                     + (f" ({', '.join(operation.files)})" if operation.files and len(entry.files) > 1 else "")
                     for operation in entry.operations)
    else:
        lines.append("operations: none of its own; the document types it serves have them")
    return "\n".join(lines)


def as_data() -> dict[str, Any]:
    """The table as data, for the JavaScript side (``--js``) and its parity test."""
    return {
        "operations": list(OPERATIONS),
        "views": list(VIEWS),
        "documentTypes": [
            {"id": entry.id, "title": entry.title, "wire": entry.wire, "extensions": list(entry.extensions),
             "mime": entry.mime, "view": entry.view, "operations": list(entry.operation_names),
             "decorator": entry.decorator, "held": entry.held}
            for entry in _TYPES
        ],
        "aliases": dict(ALIASES),
        "kept": {backend: list(kept) for backend, kept in KEPT.items()},
    }


def as_docs() -> dict[str, Any]:
    """The table as data for the documentation site, which says of every type and integration what this
    table says: each type's summary, the content it carries, its operations and what writes it, and each
    integration's extra, its size and where it runs. Fuller than ``as_data``, which every page's build loads;
    the site's copy (``--docs``) is held to this by the same parity test."""
    def operations(entry: Any) -> list[dict[str, Any]]:
        return [{"name": operation.name, "summary": operation.summary, "integration": operation.integration,
                 "engine": operation.engine, "files": list(operation.files)} for operation in entry.operations]

    return {
        "operations": list(OPERATIONS),
        "verbs": {verb: list(names) for verb, names in VERBS.items()},
        "modes": dict(MODES),
        "integrationOperations": list(INTEGRATION_OPERATIONS),
        "views": list(VIEWS),
        "documentTypes": [
            {"id": entry.id, "title": entry.title, "summary": entry.summary, "extensions": list(entry.extensions),
             "mime": entry.mime, "view": entry.view, "content": list(entry.content),
             "operations": operations(entry), "decorator": entry.decorator, "held": entry.held, "reader": entry.reader,
             "readerIntegration": entry.reader_integration,
             "edit": None if entry.edit is None else {
                 "integration": entry.edit.integration, "noun": entry.edit.noun, "hands": entry.edit.hands,
                 "changes": list(entry.edit.changes)},
             "producers": [{"integration": producer.integration, "accepts": producer.accepts,
                            "provides": list(producer.provides)} for producer in producers_for(entry.id)]}
            for entry in _TYPES
        ],
        "aliases": dict(ALIASES),
        "kept": {backend: list(kept) for backend, kept in KEPT.items()},
        "integrations": [
            {"name": entry.name, "summary": entry.summary, "extra": entry.extra, "process": entry.process,
             "operations": operations(entry), "files": list(entry.files), "modules": list(entry.modules),
             "distributions": list(entry.distributions), "commands": list(entry.commands), "holds": entry.holds,
             "downloadMb": entry.download_mb, "alongside": list(entry.alongside), "python": entry.python,
             "platforms": list(entry.platforms),
             "program": None if entry.probe is None else {
                 "name": entry.probe.program, "minimum": entry.probe.minimum, "override": entry.probe.override}}
            for entry in INTEGRATIONS.values()
        ],
    }


def as_docs_json() -> str:
    """``as_docs`` as the file the documentation site reads, ``apps/docs/src/lib/docs/registry.generated.json``."""
    return json.dumps(as_docs(), indent=2, ensure_ascii=False) + "\n"


_JS_HEAD = ("// GENERATED from the library's document type registry (cad.registry): do not edit.\n"
            "// Regenerate with `python -m cad.registry --js > packages/core/src/lib/documentTypes.generated.js`;\n"
            "// tests/python/packages/cad/test_registry.py fails when this file and the registry differ.\n")


def as_js() -> str:
    """The table as the ES module ``@cad/core``'s ``lib/documentTypes.generated.js`` is."""
    body = json.dumps(as_data(), indent=2, ensure_ascii=False)
    return f"{_JS_HEAD}export const DOCUMENT_TYPE_REGISTRY = Object.freeze({body});\n"


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--js"]:
        sys.stdout.write(as_js())
        return 0
    if argv == ["--json"]:
        sys.stdout.write(json.dumps(as_data(), indent=2) + "\n")
        return 0
    if argv == ["--docs"]:
        sys.stdout.write(as_docs_json())
        return 0
    if len(argv) == 1 and argv[0] in DOCUMENT_TYPES:
        sys.stdout.write(help_text(resolve(argv[0])) + "\n")
        return 0
    if len(argv) == 1 and argv[0] in INTEGRATIONS:
        sys.stdout.write(integration_help(argv[0]) + "\n")
        return 0
    sys.stderr.write(f"usage: python -m cad.registry --js | --json | --docs | {{{','.join([*DOCUMENT_TYPES, *INTEGRATIONS])}}}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
