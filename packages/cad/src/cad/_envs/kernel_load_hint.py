"""Name the blocker when Windows refuses to load the CAD kernel.

The kernel the library and build123d run on is ``nanocct``: a native module per
OCCT toolkit (``nanocct/_TKernel.pyd``, ``_TKBRep.pyd``, ... and ``_AddOns.pyd``),
which its wheel ships, with OCCT's own DLLs, WITHOUT an Authenticode signature.
Windows 11's Smart App Control blocks unsigned native code, so on a machine where
it is on -- which is the default state of a fresh install -- every command that
imports the kernel fails with::

    ImportError: DLL load failed while importing _TKernel: ...

Nothing in that message says who refused the load, and the only record is
Event ID 3077 in the CodeIntegrity operational log. An agent that sees the
ImportError reinstalls, retries and gives up; a user who does find the event
still has to learn that Smart App Control has no per-app exception. So the
CLI failure reporter and ``cad doctor`` say all of that in the place the
failure is read.

``kernel_load_hint`` is deliberately narrow: a Windows ``ImportError`` whose
message is the loader's ``DLL load failed`` naming one of nanocct's modules. ``ModuleNotFoundError``
is a missing install and already has its own hint; a failure on any other
platform is not this. A command can fail on any import, and it says nothing
about a module it cannot name the cause for.

``native_load_hint`` is the wider one, for a caller that knows the failed
import was a native module cad itself needed. The engine's kernel processes
are one such case (``engine.serve.KernelProcessesUnavailable``): on Windows a
pool needs ``_multiprocessing.pyd``, and a refused load of it once failed
``cad_show`` on a machine where every other module loaded. The cause has the
same shape as the kernel's: the loader names the module and not who refused it, and
the record is the same Event ID 3077. So that hint names the refused module and
the blockers that refuse one file and not its neighbours (Smart App Control's
per-file verdict, another application control policy, antivirus). For the
kernel's modules it stays the hint above, word for word. ``unavailable`` is a kernel-processes failure's text with that hint, as
the engine answers what reads a document with its kernel (an inspection, a snapshot, an export).
"""

from __future__ import annotations

import re
import sys

_REFUSED_MODULE = re.compile(r"DLL load failed while importing ([A-Za-z_][\w.]*)")
# nanocct's native modules: one per OCCT toolkit (``_TKernel``, ``_TKBRep``, ...) and its add-ons; the loader names
# the module by its last part.
_KERNEL_MODULE = re.compile(r"(?:nanocct\.)?(?:_TK\w+|_AddOns)|nanocct")

SMART_APP_CONTROL_HINT = (
    "hint: Windows refused to load the CAD kernel's native modules (nanocct). On Windows",
    "11 the usual cause is Smart App Control: it blocks native code that is not",
    "Authenticode-signed, and nanocct's are not signed. Event Viewer > Applications",
    "and Services Logs > Microsoft > Windows > CodeIntegrity > Operational records the",
    "refusal as Event ID 3077, naming the .pyd.",
    "Smart App Control has no per-app exception. Either turn it off (Settings > Privacy",
    "& security > Windows Security > App & browser control > Smart App Control settings;",
    "once off it can only be turned back on by reinstalling Windows) or run the CAD",
    "tools under WSL, where it does not apply. `python -c \"import nanocct.all\"` succeeds",
    "once the kernel loads.",
)


def _refused_kernel_load(text: str) -> bool:
    found = _REFUSED_MODULE.search(text)
    return found is not None and _KERNEL_MODULE.fullmatch(found.group(1)) is not None


def kernel_load_hint(
    failure: BaseException | str, *, platform: str | None = None
) -> tuple[str, ...] | None:
    """The Smart App Control hint lines for ``failure``, or None when it is not
    a refused kernel load on Windows.

    ``failure`` is the exception a command caught, or the last line of a
    subprocess's stderr (``cad doctor`` probes the kernel in a fresh
    interpreter, so it only has the text). ``platform`` defaults to the running
    one; tests pass ``"win32"`` from any host.
    """
    if (platform or sys.platform) != "win32":
        return None
    if isinstance(failure, BaseException):
        # A missing kernel is a pip problem with its own hint, not a refused load.
        if not isinstance(failure, ImportError) or isinstance(failure, ModuleNotFoundError):
            return None
        text = str(failure)
    else:
        text = failure
    if not _refused_kernel_load(text):
        return None
    return SMART_APP_CONTROL_HINT


NATIVE_MODULE_HINT = (
    "hint: Windows refused to load {module}, a native module (.pyd) CAD needs. Smart App",
    "Control, another application control policy or antivirus software blocks native",
    "code it does not trust, one file at a time. Event Viewer > Applications and",
    "Services Logs > Microsoft > Windows > CodeIntegrity > Operational records a Smart",
    "App Control or application control refusal as Event ID 3077, naming the .pyd;",
    "antivirus keeps its own log. Allow that file there, or turn Smart App Control off",
    "(Settings > Privacy & security > Windows Security > App & browser control > Smart",
    "App Control settings; once off it can only be turned back on by reinstalling",
    "Windows), or run the CAD tools under WSL, where none of these apply.",
)


def native_load_hint(
    failure: BaseException | str, *, platform: str | None = None
) -> tuple[str, ...] | None:
    """The hint lines for a native module Windows refused to load, whichever
    module the loader names. The kernel's get ``SMART_APP_CONTROL_HINT``; any other module
    gets ``NATIVE_MODULE_HINT``, naming that module. None off Windows, for a
    missing module (``ModuleNotFoundError``), or for any error that is not the
    loader's ``DLL load failed while importing <module>``. ``failure`` and
    ``platform`` are read as ``kernel_load_hint`` reads them.
    """
    if (platform or sys.platform) != "win32":
        return None
    if isinstance(failure, BaseException):
        if not isinstance(failure, ImportError) or isinstance(failure, ModuleNotFoundError):
            return None
        text = str(failure)
    else:
        text = failure
    found = _REFUSED_MODULE.search(text)
    if found is None:
        return None
    module = found.group(1)
    if _KERNEL_MODULE.fullmatch(module):
        return SMART_APP_CONTROL_HINT
    return tuple(line.format(module=module) for line in NATIVE_MODULE_HINT)


# Linux: the loader's word for a shared library the system lacks, which the kernel links against (a slim
# container image has no OpenGL, which nanocct's OpenGL toolkit needs, nor X11 and expat, which most of its
# libraries link: the loader names whichever it meets first). The package names are those of Mesa's OpenGL, which
# brings all three.
_MISSING_LIBRARY = re.compile(r"(lib[\w.+-]*\.so(?:\.\d+)*): cannot open shared object file")
LIBGL_PACKAGES = "Debian, Ubuntu: sudo apt-get install libgl1; Fedora: sudo dnf install mesa-libGL"
_WITH_LIBGL = ("libX11.", "libexpat.")


def system_library_hint(failure: BaseException | str, *, platform: str | None = None) -> tuple[str, ...] | None:
    """One hint line for a CAD kernel that Linux could not load for want of a system library (``libX11.so.6`` on a
    slim image): which library, and for OpenGL's and those it brings the package that has it. None anywhere else. ``failure`` and
    ``platform`` are read as ``kernel_load_hint`` reads them."""
    if not (platform or sys.platform).startswith("linux"):
        return None
    found = _MISSING_LIBRARY.search(str(failure))
    if found is None:
        return None
    library = found.group(1)
    if library.startswith("libGL."):
        return (f"hint: the CAD kernel needs Mesa's OpenGL library, {library}, which this system lacks "
                f"({LIBGL_PACKAGES}).",)
    if library.startswith(_WITH_LIBGL):
        return (f"hint: the CAD kernel needs the system library {library}, which this system lacks; Mesa's OpenGL "
                f"library brings it with the others the kernel needs ({LIBGL_PACKAGES}).",)
    return (f"hint: the CAD kernel needs the system library {library}, which this system lacks: install the "
            "package that has it.",)


def unavailable(error: BaseException) -> str:
    """The text of a request that failed because the engine could not start its kernel processes
    (``engine.serve.KernelProcessesUnavailable``): the engine's words, then, on Windows where the loader refused
    a native module, the hint naming it (``native_load_hint``)."""
    hint = native_load_hint(error.__cause__ or str(error))
    return f"{error}\n{' '.join(hint)}" if hint else str(error)
