"""cad: CAD models as Python, built by its engine (``cad._engine``) into documents and the files they
declare.

The library is for writing models; what is done to a file is the ``cad`` command's (``cad export SRC DST``, ``cad
inspect FILE``, ``cad snapshot``, ``cad dfm``, ``cad fea``, ``cad kicad drc``, ``cad mujoco check``), and the
library has no function for it. The root holds ``__version__``, ``CadDeprecationWarning``, two verbs on what a
program holds and the document types. ``export`` writes a shape a program holds, or the handle a model's call
returns, to a file, its format by its suffix (``as_`` naming the kind where the suffix cannot); ``save`` saves a
shape as a model's ``.xbf``. The document types are one object each (``cad.registry``):
``xbf`` (the engine's own document, saved as its ``.xbf``, which a model built from code writes and the engine
holds in its memory), ``step``, ``glb``, ``stl``, ``threemf``, ``dxf``, ``urdf``, ``srdf``, ``kicad_pcb``,
``kicad_sch`` and ``gsl`` (a GSL model: an implicit field, which omega-core's gsl checks and meshes). A type is its
decorator where it has one (``@xbf``, ``@step("arm.step")``), its edit where its
files are changed in place (``with kicad_pcb.edit("board.kicad_pcb") as board:``) and its reader where it has
one (``step.read``, ``xbf.read``). Our helpers that take build123d's objects are
the build123d integration's, ``cad.build123d`` (``memo``, ``paint``, the AP242 mechanism, a GLB's
``animation``, measurements); those that take trimesh's are the trimesh integration's,
``cad.trimesh`` (a mesh's 3D printing measurements: ``printing``, ``orientations``); those that call
MuJoCo are the mujoco integration's, ``cad.mujoco`` (a document as a ``mujoco.MjSpec``, a part's collision chosen on
it and the spec saved: ``spec``, ``fit``, ``save``); those that take Blender's are the blender integration's,
``cad.blender`` (``load``: a GLB in Blender's scene, for a render); and the code that runs omega-core's gsl for the
``gsl`` type's commands is the omega integration's, ``cad.omega``, which has no names of its own. Process control
(``cad server``) is the ``cad`` command's too. Every
name loads on first use: ``import cad`` imports no CAD kernel, and ``import build123d`` binds a module the kernel
loads into on its first attribute (``_internal/lazy_kernel.py``). The earlier spellings (``cad.read_step``,
``cad.ap242``, ``cad.model``, ...) are aliases of what they name now, each saying so once (``_compat/aliases.py``);
a function the library had for a file (``cad.inspect``, ``cad.step.dfm``, ...) answers in one line that names the
command (``REMOVED``).
"""

import time as _time
from functools import cache as _cache
from typing import TYPE_CHECKING as _TYPE_CHECKING

# When this library's code began to load in this process: what measures a manufacturing check here
# (``cad._engine._measuring.measuring``, taken when one is first asked) says a code edited since as no other's.
_LOADED_NS = _time.time_ns()
del _time

# Before anything imports build123d, which every entry point of the library eventually does:
# build123d parses EVERY font in the system font folders at import time, with no
# per-file guard, so one malformed file aborts the import and every cad command
# with it (issue #322, upstream in build123d's register_folder), as does a font with
# no family name, whose empty name OCCT refuses (#636). This hides the fonts build123d
# cannot register from that one listing.
#
# It belongs here rather than in a launcher because the `cad` command, the engine's
# warm workers and `python -m cad.X` children all reach the library by different routes, and a
# fix that covered only one of them would leave the builds it spawns still broken.
#
# Cost where nothing is wrong: one str.endswith per glob call. CAD_FONT_GUARD=0
# opts out.
from cad._internal.font_scan import install_font_guard as _install_font_guard
from cad._internal.lazy_kernel import install as _install_lazy_kernel

# ``import build123d as bd`` binds a module the kernel loads into on its first attribute
# (``_internal/lazy_kernel.py``). The wheel's cad.pth installs it at interpreter
# start; this covers an editable install, where that file is not placed. Idempotent.
_install_lazy_kernel()
del _install_lazy_kernel

_install_font_guard()
del _install_font_guard

# The library installs nothing of the server's: what the engine's verbs did is told to the functions in
# cad._engine.api.observers, which the server's commands fill (``cad._telemetry.observers``),
# and a process the server did not start -- a model's own, in the CAD kernel environment -- counts nothing.

# The document types (``cad.registry``), each a subpackage that is a ``DocumentType``. ``cad.model``, the earlier
# spelling of ``cad.xbf``, is an alias of it (``_internal/aliases.py``).
_TYPES = ("xbf", "step", "stl", "glb", "threemf", "dxf", "urdf", "srdf", "kicad_pcb", "kicad_sch", "gsl")

# The integrations' namespaces (``cad.registry.INTEGRATIONS``): our helpers that take each tool's objects.
_INTEGRATIONS = ("build123d", "kicad", "trimesh", "mujoco", "coacd", "netgen", "calculix", "blender", "omega",
                 "orcaslicer")

# The verbs on what a program holds (``_internal/verbs.py``): a shape or a model's handle written to a file, a shape
# saved as a model.
_VERBS = ("save", "export")

#: The functions the root had for a file and has no more (0.12), each answered by the line that names the command
#: that does it: an ``ImportError``, which ``from cad import inspect`` passes on as it is (``__getattr__``).
REMOVED = {
    name: f"cad.{name} is no longer part of cad (removed in 0.12): what is done to a file is the cad command's, "
          f"`{command}` (--json answers its result as data)"
    for name, command in (("inspect", "cad inspect FILE"), ("snapshot", "cad snapshot SRC OUT.png"),
                          ("dfm", "cad dfm FILE"), ("fea", "cad fea FILE"))}

__all__ = [
    "__version__",
    "CadDeprecationWarning",
    *_VERBS,
    *_TYPES,
]

from cad._compat.aliases import CadDeprecationWarning
from cad._compat.aliases import install as _install_aliases

_install_aliases()
del _install_aliases


def __getattr__(name: str):
    if name in REMOVED:
        raise ImportError(REMOVED[name], name=f"{__name__}.{name}")
    if name in _VERBS:
        from cad._internal import verbs

        value = getattr(verbs, name)
        globals()[name] = value
        return value
    if name in _TYPES or name in _INTEGRATIONS:
        import importlib

        return importlib.import_module(f"{__name__}.{name}")
    if name == "__version__":
        return _resolve_version()
    from cad._compat.aliases import lookup

    return lookup(__name__, name)


def __dir__() -> list[str]:
    """Its public names (``__all__``) and the submodules imported so far: what ``dir()`` and
    completion offer, without loading any of them, nor the kernel."""
    # A submodule by its own name: a module alias imported (``cad.model``, which is ``cad.xbf``) is none.
    return sorted({*__all__, *(name for name, value in globals().items() if name.startswith("__")
                               or getattr(value, "__name__", "") == f"{__name__}.{name}")})


if _TYPE_CHECKING:
    # Mirrors the lazy __getattr__ above so type checkers and editors see the root without importing
    # the kernel. Every name here must have a branch there.
    from cad import dxf, glb, gsl, kicad_pcb, kicad_sch, srdf, step, stl, threemf, urdf, xbf
    from cad._internal.verbs import export, save


@_cache
def _resolve_version() -> str:
    """The version declared beside this very package (``_internal.version.declared_version``):
    the source tree's pyproject for a checkout, the dist-info beside it for an install.
    Never the first ``cad`` metadata on ``sys.path``, which can be another install's.
    Resolved once per process: the code that answers cannot change under a running one."""
    import pathlib

    from cad._internal.version import declared_version

    return declared_version(pathlib.Path(__file__).resolve().parent)
