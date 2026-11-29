"""A DXF flattened into the viewer's 2D render payload by ezdxf's drawing add-on, in a kernel process.

One function does the work: ``ezdxf``'s frontend walks the modelspace and
hands a backend the primitives every entity reduces to — dimensions exploded
to their lines, arrow heads and text, hatches to fills or pattern lines, block
references to the geometry of their contents, MTEXT to its laid-out lines and
words. Nothing here knows about LINE or ARC or HATCH; the add-on already
resolved all of that, which is the whole reason this module is 500 lines
instead of 4000.

Coordinates are DXF modelspace coordinates, **y up**, rounded to
``_COORDINATE_DECIMALS`` places. Rounding is not cosmetic: a flat pattern's
payload shrinks ~3x, and the rounded numbers are also what ``bounds`` is
computed from, so a consumer that fits the view to ``bounds`` fits it to the
geometry it will actually draw.

Text
----
Text stays text. The add-on would outline every glyph into filled paths — about
23 KB of payload, and most of the render's time, per line of text, so a sheet of
notes became a hundred megabytes nobody could open. Instead the pipeline's one
text hook (``draw_text``) is given the string where the add-on has placed it: a
``text`` primitive carries the string, the font it is set in, its cap height,
the advance width ezdxf measured for it in that font, and the affine transform
from its own space (baseline-left at the origin, y up) to the drawing. ezdxf has
already applied alignment, rotation, width factor, oblique, mirroring and block
transforms to that transform, and broken MTEXT into lines and words; a client
sets the string at that cap height, stretches it to that width (so a font that
differs from ezdxf's keeps the layout ezdxf computed), and paints it. Text inside
a clipped block reference is still outlined, because only paths can be clipped.

Entities
--------
Every primitive names the modelspace entity it came from (``entity``: its
handle, the id DXF gives every entity and keeps across saves). The add-on
reports the TOP-LEVEL handle, so the lines, arrows and text of a DIMENSION all
name the DIMENSION, and everything a block reference draws names its INSERT —
a block's contents have no modelspace handle of their own. ``entities`` lists
each entity that drew something, in first-seen order: its handle, its DXF
type, its own layer, the block an INSERT places, and a CIRCLE's or ARC's
centre and radius (in drawing coordinates), so a client can name what it picks
and snap to a hole's centre without parsing DXF. A layer row counts the
entities that drew on it (an INSERT whose contents sit on two layers counts on
both).

The default pen
---------------
A DXF entity that resolves to ACI 7 has no colour of its own: 7 means
"whatever contrasts with the background", which is why AutoCAD draws it white
on black and black on white. ezdxf answers that question by guessing a
background, and a payload that bakes in the guess is wrong in one of the two
themes. So the frontend is handed an explicit layout foreground — a SENTINEL
colour — and every primitive that comes back wearing it is emitted with
``color: null``, meaning "paint this with the theme's foreground". Every other
ACI and every true colour is a literal ``#rrggbb``.

The sentinel is a colour no ACI in the palette resolves to. A true colour that
happens to equal it exactly would be read as the default pen; that is the one
degenerate case, and it costs a near-black line the theme's foreground instead
of its own near-black.

Where it runs
-------------
In a kernel process, never in the server's: ezdxf is the build123d extra's,
which the kernel environment holds and the server's core does not. The
viewer's route starts one drawing process as the engine starts a STEP's
reader (``drawing_processes``: ``serve._process_pool``, the kernel
environment made first where it is not) and hands it each drawing's bytes
(``drawn``), and the process answers the payload's bytes. Where no kernel
process can start, the route answers as a STEP's open does: the engine's
``KernelProcessesUnavailable`` in its one line.

Storage
-------
Nothing is stored. The viewer's route holds the payloads it rendered in its
own memory, by the bytes it read, and renders those bytes
(``drawn(path, data)``; the server's ``viewer/drawings.py``).
"""

from __future__ import annotations

import contextlib
import io
import json
import random
import threading
import traceback
from pathlib import Path

__all__ = [
    "DRAWING_PAYLOAD_SCHEMA_VERSION",
    "DrawingReadError",
    "build_drawing_payload",
    "drawing_processes",
    "drawn",
    "encode_drawing_payload",
    "read_drawing_document",
]

# Bumped when the payload's SHAPE changes. It rides in the payload (a client
# checks it before drawing). 2: text is a `text` primitive and the
# payload lists its `fonts`, where 1 outlined every glyph into `filled-paths`.
# 3: every primitive names its `entity` (a handle), the payload lists its
# `entities`, and a layer row counts `entities` rather than primitives.
DRAWING_PAYLOAD_SCHEMA_VERSION = 3

# The layout foreground handed to ezdxf, and therefore the exact colour every
# default-pen primitive comes back wearing. Not in the ACI palette; see the
# module docstring.
_DEFAULT_PEN_SENTINEL = "#010203"
# The background only decides which foreground ezdxf would have guessed, and we
# do not let it guess. It is still pinned so nothing downstream varies with it.
_SENTINEL_BACKGROUND = "#ffffff"

_COORDINATE_DECIMALS = 4
# A text transform's linear part (rotation, width factor, oblique, scale) is
# kept finer than a coordinate: it multiplies the whole length of a line of text.
_LINEAR_DECIMALS = 6

# ezdxf's own primitive names, unchanged: "point", "lines", "path",
# "filled-paths", "filled-polygon". Renaming them would create a second
# vocabulary for one set of shapes. "text" is this module's: ezdxf has no
# primitive for a string it has not outlined.
_TEXT = "text"

# ezdxf offsets a pattern hatch's base lines by `random.random()` "to avoid
# intersections" with the boundary's corners, from the PROCESS-WIDE random
# module. Left alone, the same drawing renders differently every time and
# nothing downstream of this module can be compared, diffed or byte-pinned. The
# stream is seeded to a constant for the render and restored afterwards, under
# a lock so two renders cannot interleave their seeding. The constant is
# arbitrary; only its fixity matters.
_JIGGLE_SEED = 0x64786673
_render_guard = threading.Lock()


class DrawingReadError(ValueError):
    """A ``.dxf`` that cannot be turned into a payload, with the reason.

    A ``ValueError``, so the Viewer's GET funnel answers 400 with the message —
    which is why every message here names what is wrong AND what to do.
    """


# --- reading ---------------------------------------------------------------


def read_drawing_document(path, data=None):
    """The parsed ``ezdxf`` document, recovering a damaged file once.

    ``ezdxf.readfile`` is strict. When it rejects the structure,
    ``ezdxf.recover.readfile`` re-reads the same bytes tolerantly (it repairs
    the classes of damage other CAD software writes); anything it cannot make
    sense of raises with the reason rather than an empty drawing.

    ``data`` is the file's bytes, read already: they are parsed as ``readfile``
    parses a file (a binary DXF by its sentinel, else text in the encoding its
    header names, with universal newlines), and ``path`` only names them.
    """
    import ezdxf
    import ezdxf.recover

    text = str(path)
    try:
        return ezdxf.readfile(text) if data is None else _document_of(bytes(data))
    except FileNotFoundError:
        raise DrawingReadError(f"{Path(text).name} does not exist; check the path") from None
    except (PermissionError, IsADirectoryError) as error:
        raise DrawingReadError(
            f"{Path(text).name} could not be opened ({error}); "
            "check that it is a file this user may read"
        ) from None
    except (ezdxf.DXFError, OSError, ValueError, UnicodeDecodeError):
        # Everything else is "these bytes did not parse", however ezdxf spells
        # it — a bad structure is a DXFStructureError, but a file that is not a
        # DXF at all comes back as a bare OSError. Both get the second attempt.
        pass
    try:
        if data is None:
            document, _auditor = ezdxf.recover.readfile(text)
        else:
            document, _auditor = ezdxf.recover.read(io.BytesIO(bytes(data)))
    except (ezdxf.DXFError, OSError, ValueError) as error:
        raise DrawingReadError(
            f"{Path(text).name} is not a readable DXF ({error}); "
            "re-export it from the program that made it, or run "
            "`ezdxf audit` on it to see what is damaged"
        ) from None
    return document


_BINARY_DXF = b"AutoCAD Binary DXF\r\n\x1a\x00"


def _document_of(data: bytes):
    """A DXF's bytes parsed as ``ezdxf.readfile`` parses its file."""
    import ezdxf
    from ezdxf.document import Drawing
    from ezdxf.filemanagement import dxf_stream_info
    from ezdxf.lldxf.tagger import binary_tags_loader
    from ezdxf.lldxf.validator import is_dxf_stream

    if data[: len(_BINARY_DXF)] == _BINARY_DXF:
        return Drawing.load(binary_tags_loader(data, errors="surrogateescape"))
    probe = data.decode("utf-8", errors="ignore")
    if not is_dxf_stream(io.StringIO(probe, newline=None)):
        raise OSError("not a DXF file")
    encoding = dxf_stream_info(io.StringIO(probe, newline=None)).encoding
    return ezdxf.read(io.StringIO(data.decode(encoding, errors="surrogateescape"), newline=None))


# --- rendering -------------------------------------------------------------


class _DefaultPenLayers(dict):
    """``RenderContext.layers`` with ONE change: an undefined layer is ACI 7.

    An entity may name a layer the LAYER table never defined. ezdxf falls back
    to a module-level default whose colour is a hard-coded white — invisible on
    a light theme, and not what a CAD program does with such a file (it creates
    the layer with the default pen). The fallback here resolves to the default
    pen instead, so the entity is drawn with the theme's foreground.
    """

    __slots__ = ("_fallback",)

    def __init__(self, layers, fallback):
        super().__init__(layers)
        self._fallback = fallback

    def get(self, key, default=None):
        found = dict.get(self, key)
        return self._fallback if found is None else found


_text_pipeline_class = None


def _text_pipeline(backend):
    """ezdxf's 2D render pipeline, with ONE change: text reaches the backend as text.

    ``RenderPipeline2d.draw_text`` is the single place every TEXT, ATTRIB, MTEXT
    line, MTEXT word and dimension label passes through, already placed: the
    string (one line, never a newline), the transform from its own space to the
    drawing, and its cap height. ezdxf outlines it there; this hands the backend
    a ``text`` record instead (the module docstring). What it does not take over
    it leaves to ezdxf: an empty string draws nothing, and text inside a clipping
    boundary (a clipped block reference) is outlined so the clip applies to it.
    """
    global _text_pipeline_class
    if _text_pipeline_class is None:
        from ezdxf.addons.drawing.pipeline import RenderPipeline2d, prepare_string_for_rendering

        class _TextPipeline(RenderPipeline2d):
            def draw_text(self, text, transform, properties, cap_height, dxftype="TEXT"):
                face = properties.font or getattr(self, "default_font_face", None)
                if self.clipping_portal.is_active or face is None:
                    super().draw_text(text, transform, properties, cap_height, dxftype)
                    return
                if not text.strip():
                    return
                text = prepare_string_for_rendering(text, dxftype)
                try:
                    width = self.text_engine.get_text_line_width(text, face, cap_height)
                    descender = self.text_engine.get_font_measurements(face, cap_height).descender_height
                except (RuntimeError, ValueError):
                    # Where ezdxf cannot measure a string it cannot outline either, and draws nothing.
                    return
                # A row-vector Matrix44: x' = x*m00 + y*m10 + m30, y' = x*m01 + y*m11 + m31,
                # which is Canvas 2D's (a, b, c, d, e, f) read off in this order.
                linear = (transform[0, 0], transform[0, 1], transform[1, 0], transform[1, 1])
                offset = (transform[3, 0], transform[3, 1])
                self.backend.add_entity(
                    _TEXT,
                    (text, linear, offset, float(cap_height), float(width), float(descender), face),
                    self.get_backend_properties(properties),
                )

        _text_pipeline_class = _TextPipeline
    return _text_pipeline_class(backend)


_handle_backend_class = None


def _handle_backend():
    """ezdxf's JSON backend, with ONE change: each primitive's properties carry its entity's handle.

    The pipeline already hands every backend call the TOP-LEVEL entity's handle
    (``BackendProperties.handle``); the stock backend drops it when it writes
    the properties out.
    """
    global _handle_backend_class
    if _handle_backend_class is None:
        from ezdxf.addons.drawing.json import CustomJSONBackend

        class _HandleBackend(CustomJSONBackend):
            def make_properties_dict(self, properties):
                return {**super().make_properties_dict(properties), "handle": str(properties.handle or "")}

        _handle_backend_class = _HandleBackend
    return _handle_backend_class()


_naming_frontend_class = None


def _naming_frontend(context, pipeline, config):
    """ezdxf's frontend, with ONE change: it knows the modelspace entity it is drawing (``drawing``).

    Every entity reaches the frontend through ``draw_entities``, the modelspace's and a block
    reference's contents alike, and is drawn before the next is taken; a block's contents and a
    dimension's parts are virtual copies, so what they draw is their INSERT's or DIMENSION's, as
    their primitives' ``entity`` is. Once the modelspace is drawn it is ``None`` again. ``_render``
    names it where ezdxf cannot draw it.
    """
    global _naming_frontend_class
    if _naming_frontend_class is None:
        from ezdxf.addons.drawing.frontend import UniversalFrontend

        class _NamingFrontend(UniversalFrontend):
            drawing = None

            def draw_entities(self, entities, *, filter_func=None):
                super().draw_entities(self._named(entities), filter_func=filter_func)

            def _named(self, entities):
                outer = self.drawing
                for entity in entities:
                    if not entity.is_virtual:
                        self.drawing = entity
                    yield entity
                self.drawing = outer  # a block's contents drawn: its INSERT's attributes are next

        _naming_frontend_class = _NamingFrontend
    return _naming_frontend_class(context, pipeline, config=config)


# What ezdxf raises drawing an entity it cannot draw: geometry with no size where it divides by one
# (``ArithmeticError``: a block placed at scale 0, an ellipse or a hatch's elliptic edge of axis
# ratio 0, a pattern hatch at scale 0, a spline through one point twice or whose knots coincide), and
# codes it takes on trust (a spline of two equal fit points, ``IndexError``; an MTEXT attached at 0,
# ``KeyError``; a POLYLINE's flags all set, ``AttributeError``; a polyface's face record that is not
# one, ``IndexError``).
_UNDRAWABLE = (ArithmeticError, IndexError, KeyError, AttributeError)


def _render(document):
    """``(render context, ezdxf primitive dicts)`` for the modelspace.

    One of ``_UNDRAWABLE`` raised past this module's code while ezdxf draws an entity is the
    drawing's to fix, not a bug of ours: a ``DrawingReadError`` naming the entity
    (``_naming_frontend``), never a drawing drawn without it (law 16). Raised in this module's
    hooks, or with no entity being drawn, it is ours, and goes on as it is.
    """
    from ezdxf.addons.drawing import RenderContext
    from ezdxf.addons.drawing.config import Configuration, LineweightPolicy
    from ezdxf.addons.drawing.properties import LayerProperties, LayoutProperties

    modelspace = document.modelspace()
    context = RenderContext(document)
    fallback_layer = LayerProperties()
    fallback_layer.has_aci_color_7 = True
    context.layers = _DefaultPenLayers(context.layers, fallback_layer)

    backend = _handle_backend()
    # ABSOLUTE lineweights keep the frontend from scaling strokes against a
    # page size we do not have. The widths are dropped from the payload anyway
    # (the client draws hairlines), but the policy must still be pinned or the
    # frontend reads a default that could change under us. (`Frontend` is this
    # same frontend over a plain `RenderPipeline2d`.)
    frontend = _naming_frontend(
        context,
        _text_pipeline(backend),
        Configuration(lineweight_policy=LineweightPolicy.ABSOLUTE),
    )

    # The explicit layout properties are the point: without them ezdxf picks
    # the modelspace background and derives a foreground from it, and the
    # payload would encode that guess.
    layout_properties = LayoutProperties.from_layout(modelspace)
    layout_properties.set_colors(_SENTINEL_BACKGROUND, _DEFAULT_PEN_SENTINEL)
    try:
        with _seeded_randomness():
            frontend.draw_layout(modelspace, layout_properties=layout_properties)
    except _UNDRAWABLE as error:
        entity = frontend.drawing
        if entity is None or _raised_here(error):
            raise
        raise DrawingReadError(
            f"this drawing cannot be drawn: ezdxf cannot draw its {entity.dxftype()} #{entity.dxf.handle} "
            f"({type(error).__name__}: it is degenerate or malformed, a zero axis ratio, scale or size, "
            "points or knots that coincide, or a code no CAD program writes); "
            "fix or delete it in the program that made it"
        ) from None
    return context, backend.get_json_data()


def _raised_here(error: BaseException) -> bool:
    """Whether ``error`` was raised in this module's own code (a hook of ours ezdxf calls), not ezdxf's."""
    *_, (frame, _line) = traceback.walk_tb(error.__traceback__)
    return frame.f_globals.get("__name__") == __name__


@contextlib.contextmanager
def _seeded_randomness():
    """Pin the process's random stream for the length of one render.

    See ``_JIGGLE_SEED``. The lock serialises renders in a threaded server,
    which costs nothing real — a render is pure Python and holds the GIL for
    nearly all of its runtime anyway.
    """
    with _render_guard:
        state = random.getstate()
        random.seed(_JIGGLE_SEED)
        try:
            yield
        finally:
            random.setstate(state)


# --- geometry --------------------------------------------------------------


class _Extent:
    """The bounding box of the numbers actually emitted."""

    __slots__ = ("min_x", "min_y", "max_x", "max_y", "seen")

    def __init__(self) -> None:
        self.min_x = self.min_y = self.max_x = self.max_y = 0.0
        self.seen = False

    def add(self, x, y) -> None:
        if not self.seen:
            self.min_x = self.max_x = x
            self.min_y = self.max_y = y
            self.seen = True
            return
        if x < self.min_x:
            self.min_x = x
        elif x > self.max_x:
            self.max_x = x
        if y < self.min_y:
            self.min_y = y
        elif y > self.max_y:
            self.max_y = y

    def bounds(self):
        """``[minX, minY, maxX, maxY]``, or ``None`` when nothing was drawn.

        ``None`` rather than zeros: an empty modelspace has no extent, and
        ``[0,0,0,0]`` is a real (degenerate) box that a fit-to-bounds client
        would faithfully zoom to. Null says "there is nothing to fit to".
        """
        if not self.seen:
            return None
        return [self.min_x, self.min_y, self.max_x, self.max_y]


def _rounded(value):
    """One coordinate, rounded, integral when it can be.

    An int serialises shorter than the same float (``5`` vs ``5.0``) and is
    exact, which matters when a drawing carries a million of them. ``-0.0`` is
    folded to ``0`` so a value that differs only in sign of zero cannot make
    two payloads for the same drawing differ byte for byte.
    """
    number = round(float(value), _COORDINATE_DECIMALS)
    if number == 0.0:
        return 0
    integral = int(number)
    return integral if integral == number else number


def _point(coordinates, extent):
    x = _rounded(coordinates[0])
    y = _rounded(coordinates[1])
    extent.add(x, y)
    return [x, y]


def _lines(geometry, extent):
    out = []
    for line in geometry:
        x0 = _rounded(line[0])
        y0 = _rounded(line[1])
        x1 = _rounded(line[2])
        y1 = _rounded(line[3])
        extent.add(x0, y0)
        extent.add(x1, y1)
        out.append([x0, y0, x1, y1])
    return out


def _path(commands, extent):
    """An SVG-like command list.

    Bezier CONTROL points are counted into the extent as well as the on-curve
    points. The curve lies inside its control polygon, so the box is a
    conservative superset — never a box that clips geometry, which is the
    failure that matters for a fit-on-open.
    """
    out = []
    for command in commands:
        letter = command[0]
        numbers = []
        for index in range(1, len(command), 2):
            x = _rounded(command[index])
            y = _rounded(command[index + 1])
            extent.add(x, y)
            numbers.append(x)
            numbers.append(y)
        out.append([letter, *numbers])
    return out


def _polygon(vertices, extent):
    return [_point(vertex, extent) for vertex in vertices]


def _linear(value):
    """One coefficient of a text transform's linear part, rounded finer than a coordinate."""
    number = round(float(value), _LINEAR_DECIMALS)
    if number == 0.0:
        return 0
    integral = int(number)
    return integral if integral == number else number


class _Fonts:
    """The payload's ``fonts``: one row per face text is set in, in first-seen order.

    A row is what a client needs to name the face to its own font machinery —
    family, weight, italic — and nothing about where ezdxf found it: the file is
    this machine's, and the width every string is stretched to (``text``'s
    ``width``) already carries the layout ezdxf computed with it.
    """

    __slots__ = ("rows", "_index")

    def __init__(self) -> None:
        self.rows: list[dict] = []
        self._index: dict[tuple, int] = {}

    def of(self, face) -> int:
        family = str(getattr(face, "family", "") or "sans-serif")
        weight = int(getattr(face, "weight", 400) or 400)
        italic = bool(face.is_italic or face.is_oblique)
        key = (family, weight, italic)
        index = self._index.get(key)
        if index is None:
            index = self._index[key] = len(self.rows)
            self.rows.append({"family": family, "weight": weight, "italic": italic})
        return index


def _text(record, fonts, extent):
    """A ``text`` primitive's fields, its box counted into the extent.

    The box is the string's advance width by its cap height, down to the font's
    descender, put through the ROUNDED transform — the numbers a client draws
    with — so a fit to ``bounds`` holds the text it fits.
    """
    text, linear, offset, cap_height, width, descender, face = record
    a, b, c, d = (_linear(value) for value in linear)
    e, f = (_rounded(value) for value in offset)
    height = _rounded(cap_height)
    advance = _rounded(width)
    for x, y in ((0, -descender), (width, -descender), (width, cap_height), (0, cap_height)):
        _point((a * x + c * y + e, b * x + d * y + f), extent)
    return {
        "text": text,
        "font": fonts.of(face),
        "height": height,
        "width": advance,
        "transform": [a, b, c, d, e, f],
    }


def _geometry(primitive_type, geometry, extent):
    if primitive_type == "lines":
        return _lines(geometry, extent)
    if primitive_type == "point":
        return _point(geometry, extent)
    if primitive_type == "path":
        return _path(geometry, extent)
    if primitive_type == "filled-paths":
        return [_path(path, extent) for path in geometry]
    if primitive_type == "filled-polygon":
        return _polygon(geometry, extent)
    raise DrawingReadError(
        f"ezdxf emitted an unknown primitive type {primitive_type!r}; "
        "cad_server.drawing_payload needs a case for it before this drawing can be rendered"
    )


# --- colour ----------------------------------------------------------------


def _color(raw):
    """``#rrggbb``, or ``None`` for the drawing's default pen.

    Alpha is dropped. The payload's contract is an opaque pen colour per
    primitive; per-entity transparency is a separate feature and inventing a
    half-supported one here would be worse than not having it.
    """
    text = str(raw or "").strip().lower()
    if not text.startswith("#") or len(text) < 7:
        return None
    rgb = text[:7]
    return None if rgb == _DEFAULT_PEN_SENTINEL else rgb


def _layer_color(properties):
    """A LAYER table entry's own colour, or ``None`` when it is ACI 7."""
    if properties is None or getattr(properties, "has_aci_color_7", False):
        return None
    return _color(getattr(properties, "color", ""))


def _layers(context, primitives):
    """One row per layer that DREW something, in first-seen order, with the entities drawn on it.

    First-seen order rather than table order, for two reasons: a drawing's
    LAYER table routinely lists layers no entity uses (and a row with
    nothing on it is noise), and first-seen order is the order a reader meets
    the geometry, so a legend built from it matches the drawing. ``entities``
    counts the modelspace entities that drew on the layer, not the primitives
    they became: a circle is one entity however many curves draw it.
    """
    from ezdxf.addons.drawing.properties import layer_key

    drawn: dict[str, set[str]] = {}
    for primitive in primitives:
        properties = primitive["properties"]
        drawn.setdefault(str(properties["layer"]), set()).add(str(properties.get("handle") or ""))
    return [
        {
            "name": name,
            "color": _layer_color(context.layers.get(layer_key(name))),
            "entities": len(handles),
        }
        # dicts preserve insertion order, which IS first-seen order here.
        for name, handles in drawn.items()
    ]


def _entity(document, handle):
    """One ``entities`` row: what the entity under ``handle`` is, for a client to name and snap to."""
    entity = document.entitydb.get(handle) if handle else None
    if entity is None:
        return {"handle": handle, "type": "", "layer": ""}
    row = {"handle": handle, "type": entity.dxftype(), "layer": str(entity.dxf.get("layer", "0"))}
    if row["type"] == "INSERT":
        row["block"] = str(entity.dxf.get("name", ""))
    elif row["type"] in ("CIRCLE", "ARC"):
        try:
            centre = entity.ocs().to_wcs(entity.dxf.center)
            row["center"] = [_rounded(centre.x), _rounded(centre.y)]
            row["radius"] = _rounded(entity.dxf.radius)
        except (AttributeError, TypeError, ValueError):
            pass
    return row


def _entities(document, primitives):
    """One row per modelspace entity that drew something, in first-seen order (see the module docstring)."""
    seen: dict[str, None] = {}
    for primitive in primitives:
        handle = str(primitive["properties"].get("handle") or "")
        if handle:
            seen.setdefault(handle, None)
    return [_entity(document, handle) for handle in seen]


# --- units -----------------------------------------------------------------


def _units(document):
    """``$INSUNITS`` as a number, a name, and a factor to millimetres.

    ``toMillimetres`` is ``None`` for an unitless drawing (``$INSUNITS`` 0) and
    for any code ezdxf has no metric conversion for — a consumer must then
    treat the coordinates as bare drawing units rather than assume millimetres.
    """
    from ezdxf import units as ezdxf_units

    try:
        insunits = int(document.header.get("$INSUNITS", 0) or 0)
    except (TypeError, ValueError):
        insunits = 0
    try:
        name = str(ezdxf_units.unit_name(insunits))
    except (KeyError, IndexError, TypeError, ValueError):
        name = ""
    try:
        # Rounded: the table's inch factor is 25.400000000101603, and a payload
        # must not carry that as if the extra digits meant anything.
        factor = round(float(ezdxf_units.conversion_factor(insunits, ezdxf_units.MM)), 9)
    except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
        factor = None
    return {"insunits": insunits, "name": name, "toMillimetres": factor}


# --- the payload -----------------------------------------------------------


def build_drawing_payload(path, data=None) -> dict:
    """The flat 2D render payload for one ``.dxf`` file (its bytes, when ``data``
    holds them: ``read_drawing_document``).

    ``{schemaVersion, units, bounds, layers, entities, fonts, primitives}``;
    see the module docstring for the coordinate, colour, text and entity
    contracts.
    """
    document = read_drawing_document(path, data)
    context, emitted = _render(document)

    extent = _Extent()
    fonts = _Fonts()
    primitives = []
    for primitive in emitted:
        properties = primitive["properties"]
        primitive_type = str(primitive["type"])
        head = {
            "type": primitive_type,
            "layer": str(properties["layer"]),
            "color": _color(properties.get("color")),
            "entity": str(properties.get("handle") or ""),
        }
        if primitive_type == _TEXT:
            primitives.append({**head, **_text(primitive["geometry"], fonts, extent)})
        else:
            primitives.append({**head, "geometry": _geometry(primitive_type, primitive["geometry"], extent)})
    return {
        "schemaVersion": DRAWING_PAYLOAD_SCHEMA_VERSION,
        "units": _units(document),
        "bounds": extent.bounds(),
        "layers": _layers(context, emitted),
        "entities": _entities(document, emitted),
        "fonts": fonts.rows,
        "primitives": primitives,
    }


def encode_drawing_payload(payload) -> bytes:
    """The payload's exact bytes: compact, UTF-8, deterministic.

    ``allow_nan=False`` on purpose. A drawing that produced a non-finite
    coordinate would otherwise ship ``NaN``, which is not JSON and which every
    strict parser rejects at the client — far from the drawing that caused it.
    """
    try:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except ValueError as error:
        raise DrawingReadError(
            f"this drawing produced a coordinate that is not a finite number ({error}); "
            "check it for degenerate geometry (a zero-radius arc, a spline with "
            "coincident control points) in the program that made it"
        ) from None
    return text.encode("utf-8")


# --- the drawing process ----------------------------------------------------


def drawn(path, data) -> bytes:
    """The payload's bytes for a drawing's bytes (``build_drawing_payload``, ``encode_drawing_payload``):
    the drawing process's job. ``path`` only names them."""
    return encode_drawing_payload(build_drawing_payload(path, data))


def _drawing_ready() -> None:
    """The drawing process's start: ezdxf and its drawing add-on imported, so a first drawing waits
    on nothing but itself."""
    from cad.engine.serve import exit_with_parent

    exit_with_parent()
    import ezdxf.addons.drawing.frontend  # noqa: F401
    import ezdxf.recover  # noqa: F401


def drawing_processes():
    """The drawing process: a pool of one kernel process (``serve._process_pool``), kept warm for the
    drawings after the first. ``serve.KernelProcessesUnavailable`` where none can start."""
    from cad.engine.serve import _process_pool

    return _process_pool(1, initializer=_drawing_ready)
