"""``DocumentType``: what ``cad.<document_type>`` is.

Each document type's package (``cad/step/``, ``cad/urdf/``, ...) is an instance of this class, bound to
its entry in the registry (``cad.registry``) as its last line runs (``bind``). So ``from cad import
step`` is one object that is

* the type's decorator, where it has one: ``@step("out.step")`` declares a model's file (bare ``@step``,
  ``<name>.step`` beside the script), and ``@xbf`` the model's ``.xbf``;
* its reader, where it has one: ``step.read(path)``;
* privately, what the commands' side does of its files (``step._type``, a ``cad._documents.Type``);
* the vocabulary its own standard defines, where that takes no third-party objects.

What is done to a file of the type is the ``cad`` command's (``cad export``, ``cad inspect``, ``cad snapshot``,
``cad dfm``, ``cad fea``), and the type has no function for it: an operation's name under the type's
(``cad.step.export``, ``cad.stl.dfm``, ``cad.urdf.validate``, ``cad.kicad_pcb.drc``), which the library had until
0.12, answers in one line that names the command (``_former``). A file type's call given a shape
(``step(shape, "crate.step")`` is ``cad.export``'s, ``xbf(shape, "crate.xbf")`` ``cad.save``'s) answers as before
and says once that it is deprecated (``cad._compat.aliases``).

Everything loads on first use: ``import cad`` imports no CAD kernel. ``cad.model``, the earlier spelling of
``cad.xbf``, is an alias of it (``cad._compat.aliases``).
"""

from __future__ import annotations

import sys
import types
from pkgutil import resolve_name as _resolve
from typing import Any

__all__ = ["DocumentType", "XbfType", "bind"]

# A type's reader: the function that reads a file of it into a model. ``xbf``'s reads the .xbf a model is
# saved as.
_READERS = {"step": "cad._engine.model.read_step", "xbf": "cad._engine.model.read_xbf",
            "stl": "cad._engine.reader.read_mesh"}


class DocumentType(types.ModuleType):
    """A document type: its decorator, its reader and its edit, from its registry entry."""

    @property
    def entry(self) -> Any:
        """The type's row of the registry (``cad.registry.DOCUMENT_TYPES``)."""
        from cad.registry import DOCUMENT_TYPES

        return DOCUMENT_TYPES[self.__name__.rpartition(".")[2]]

    @property
    def _type(self) -> Any:
        """What the commands' side does of the type's files (a ``cad._documents.Type``: the files a page reads of
        one, its picture, what it is exported as), found by name on first use, as the registry names it
        (``implementation``): that side's code, of which the library imports none (law 3) and a model's process
        asks for none."""
        return _resolve("cad._documents:of")(self.entry.id)

    def __call__(self, target: Any = None, file: Any = None, /, *, out: Any = None, name: str | None = None,
                 tolerance: float | None = None, angle: float | None = None) -> Any:
        """``@<type>("out.<ext>", name=...)`` (or ``@<type>(out="out.<ext>")``, the decorator's 0.10 signature):
        declare the file a model writes, of this type, and nothing else; with no path (``@<type>``, ``@<type>()``),
        ``<name>.<ext>`` beside the script, the model's ``name=`` or its function's. Given a shape first
        (``<type>(shape, "out.<ext>")``), write that file of it now (``cad._engine.api.write_shape``)."""
        entry = self.entry
        if not entry.decorator:
            how = (f"; a file of it is changed in place with `with cad.{entry.id}.edit(path) as {entry.edit.noun}:`"
                   if entry.edit is not None else "")
            raise TypeError(f"cad.{entry.id} has no decorator: a {entry.title} is authored, not made by a model{how}")
        from cad._engine import model

        if model._given(target, file, out)[2] is not None:
            from cad._compat.aliases import warn

            warn(f"cad.{entry.id}(shape, ...)", f"cad.export(shape, 'part{entry.suffix}')")

        # A GLB's, an STL's or a 3MF's own mesh tolerance and angle go to the engine's decorator, which alone
        # takes them.
        return getattr(model, entry.id)(target, file, out=out, name=name,
                                        **({} if tolerance is None else {"tolerance": tolerance}),
                                        **({} if angle is None else {"angle": angle}))

    def __getattr__(self, name: str) -> Any:
        entry = self.entry
        if name == "read" and entry.id in _READERS:
            value = _resolve(_READERS[entry.id])
            self.__dict__[name] = value  # one object, every lookup: cad.read_step is cad.step.read
            return value
        if name.startswith("__"):
            raise AttributeError(name)
        gone = _former(entry).get(name)
        if gone is not None:
            # An operation under the type's name, which the library had until 0.12: the command's now, in one line.
            raise ImportError(gone, name=f"{self.__name__}.{name}")
        from cad._compat.aliases import lookup

        try:
            return lookup(self.__name__, name)
        except AttributeError:
            pass
        from cad.registry import VERBS, operation_for

        has = [*([entry.id] if entry.decorator else []), *self._names()]
        verbs = [f"cad {verb}" for verb in VERBS if operation_for(verb, entry.id) is not None]
        takes = f"{', '.join(verbs[:-1])} and {verbs[-1]}" if len(verbs) > 1 else verbs[0]
        raise AttributeError(f"cad.{entry.id} has no {name!r}; it has {', '.join(has) or 'no names of its own'}, and "
                             f"the commands {takes} take its files" if len(verbs) > 1 else
                             f"cad.{entry.id} has no {name!r}; it has {', '.join(has) or 'no names of its own'}, and "
                             f"the command {takes} takes its files")

    #: What a script declares with the type beside its decorator, by name: none but the model's (``ModelType``).
    _declarations: tuple[str, ...] = ()

    def _names(self) -> list[str]:
        """The names the type has beside its decorator: its reader, its edit and what a script declares with it."""
        entry = self.entry
        return [*(["read"] if entry.reader else []), *(["edit"] if entry.edit is not None else []),
                *self._declarations]

    def __dir__(self) -> list[str]:
        """Its names (``_names``) and Python's own: what ``dir()`` and completion offer, nothing of its package's
        imports."""
        return sorted({*(name for name in super().__dir__() if name.startswith("__")), *self._names()})

    def __repr__(self) -> str:
        entry = self.entry
        return f"<document type {entry.id!r}: {'held in memory, or ' if entry.held else ''}{', '.join(entry.extensions)}>"

#: The command that does each operation a type's package had as a function until 0.12 (``cad.step.dfm``,
#: ``cad.kicad_pcb.drc``), as the line that answers the name says it (``_former``).
_COMMANDS = {"export": "cad export SRC DST", "snapshot": "cad snapshot SRC OUT.png", "inspect": "cad inspect FILE",
             "dfm": "cad dfm FILE", "interference": "cad inspect FILE --interference",
             "ranges": "cad inspect FILE --ranges", "solve": "cad fea FILE", "validate": "cad inspect FILE",
             "drc": "cad kicad drc BOARD", "erc": "cad kicad erc SCHEMATIC"}
# What a type's command does that its package never had as a function: nothing to answer for (a DXF's checks,
# `cad inspect plate.dxf`, are new in 0.12).
_NEW = {"dxf": ("validate",)}
# KiCad's own checks, which the KiCad types' packages had too.
_KICAD_CHECKS = {"kicad_pcb": ("drc",), "kicad_sch": ("erc",)}


def _former(entry: Any) -> dict[str, str]:
    """The functions ``cad.<type>`` had and has no more (0.12), each with the line that answers it: the type's
    operations, which are the ``cad`` command's alone now, by the command that does each."""
    return {name: f"cad.{entry.id}.{name} is no longer part of cad (removed in 0.12): what is done to a file is the "
                  f"cad command's, `{_COMMANDS[name]}` (--json answers its result as data)"
                  + ("; cad.export writes a shape or a model's handle a program holds" if name == "export" else "")
            for name in (*entry.operation_names, *_KICAD_CHECKS.get(entry.id, ())) if name not in _NEW.get(entry.id, ())}


class XbfType(DocumentType):
    """``cad.xbf``: the document type of the ``.xbf`` a model is saved as, which the engine also holds by its id. Its
    decorator is the engine's model declaration itself, and its script declares its parameters with it (``xbf.param``,
    ``cad._engine.parameters.param``: the standard library alone, so ``import cad`` stays kernel-free). ``cad.model``,
    its earlier spelling, is a module alias of it (``cad._compat.aliases``)."""

    _declarations = ("param",)

    def __getattr__(self, name: str) -> Any:
        if name == "param":
            # The function itself, never a wrapper: it reads the frame that calls it (a module's top level).
            from cad._engine.parameters import param

            self.__dict__[name] = param
            return param
        return super().__getattr__(name)

    def __call__(self, target: Any = None, file: Any = None, /, *, out: Any = None,  # type: ignore[override]
                 name: str | None = None, animations: Any = None) -> Any:
        """``@xbf``, ``@xbf(name=...)`` or ``@xbf("XBF/arm.xbf")``: declare a model and the ``.xbf`` each
        run saves it as, at its path relative to the script, else ``<name>.xbf`` beside it
        (``cad._engine.model.model``). A shape a program holds is saved as a model by ``cad.save(shape,
        "plate.xbf")``."""
        from cad._engine import model

        if model._given(target, file, out)[2] is not None:
            from cad._compat.aliases import warn

            warn("cad.xbf(shape, ...)", "cad.save(shape, 'part.xbf')")
        return model.model(target, file, out=out, name=name, animations=animations)


def bind(module_name: str) -> None:
    """Make the module ``module_name`` (a type's package) a ``DocumentType`` (``cad.xbf`` an ``XbfType``)."""
    sys.modules[module_name].__class__ = XbfType if module_name.rpartition(".")[2] == "xbf" else DocumentType
