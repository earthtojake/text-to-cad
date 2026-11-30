"""The nets KiCad moved in a ``kicad_pcb.edit``: each track, via, copper shape and zone whose net it changed.

KiCad's connectivity gives an item of copper the net of a pad its copper overlaps, on any layer: when it loads the
board, and again at each commit. A ground via dropped on a supply pad becomes a supply via, a copper polygon joined
to it goes with it, and the save writes them so; KiCad's DRC then sees that net's copper, not a short. The edit
(``_session``) watches for it on the KiPy board it hands the block, by each item's id: the net KiCad holds for every
item of these kinds as the block begins; the net the block gives one (``create_items``, ``update_items``: a net it
asked for that differs from the one KiCad held for the item then); and the one KiCad holds for each at the save,
which it writes. Each whose saved net is not the one it should have -- the block's, else the one it had as the block
began -- is a :class:`NetChange`, said on stderr and kept on the board as ``net_changes``. No file is read.

What is not a change: an item the block deleted, one KiCad made itself (a teardrop's zone), one that carried no net
(KiCad naming a netless track by the pad it touches is how it connects one), a net renamed or removed whole (a
netlist import's), whose old name no item or pad carries any more, and an item KiCad moved as it loaded the board
(the file's net is not read: the item is on the pad's net as the block begins). The pad an item overlaps is one
of the pads KiCad's connectivity joins it to (``get_connected_items``) that KiCad's own hit test finds under its
copper on a copper layer both are on; an item that overlaps none is named as joined to another moved item KiCad
connects it to.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Any

__all__ = ["NetChange", "Watch"]

#: The kinds whose nets are watched, each by the call that lists them on KiPy's board.
_KINDS = (("track", "get_tracks"), ("via", "get_vias"), ("zone", "get_zones"), ("shape", "get_shapes"))


@dataclass(frozen=True)
class NetChange:
    """An item whose net KiCad changed: its ``kind`` (track, via, shape, zone), uuid (``id``), the reference that
    names it (``ref``, ``#via:<uuid>``), the net it should have (``was``: the block's, else KiCad's as the block
    began) and the one KiCad saved (``now``); ``pad`` the pad of ``now`` its copper overlaps (``#J3.1``), else
    ``joined`` a moved item KiCad connects it to (``#via:<uuid>``), when either is found."""

    kind: str
    id: str
    ref: str
    was: str | None
    now: str | None
    pad: str | None = None
    joined: str | None = None

    def as_data(self) -> dict[str, Any]:
        return {"kind": self.kind, "id": self.id, "ref": self.ref, "was": self.was, "now": self.now,
                "pad": self.pad, "joined": self.joined}

    def line(self, board: str) -> str:
        """The warning it is said as, on stderr: what KiCad saved, why where it is found, and what to do."""
        said = f"warning: {board}: KiCad saved {self.kind} {self.ref} on {self.now or 'no net'}, not {self.was}"
        if self.joined and not self.pad:
            return (f"{said}: it touches {self.joined}, which KiCad moved too; move that clear of other nets' pads, "
                    f"then give both {self.was} again")
        return (said + (f": it overlaps pad {self.pad} of {self.now}" if self.pad else "")
                + "; move it clear of other nets' pads on every copper layer it spans (a through via spans them all), "
                f"then give it {self.was} again")


def _net(item: Any) -> str | None:
    return getattr(getattr(item, "net", None), "name", None) or None


def _uuid(item: Any) -> str | None:
    value = getattr(getattr(item, "id", None), "value", None)
    return str(value).lower() if value else None


def _part(pad: Any) -> str:
    """The uuid of the footprint ``pad`` is of."""
    return str(getattr(pad.parent, "value", "")).lower()


def _watched(board: Any) -> dict[str, tuple[str, str | None, Any]]:
    """Every item of the watched kinds on KiPy's open ``board``: ``{uuid: (kind, net, item)}``."""
    found: dict[str, tuple[str, str | None, Any]] = {}
    for kind, listed in _KINDS:
        for item in getattr(board, listed)():
            uuid = _uuid(item)
            if uuid is not None and hasattr(item, "net"):
                found[uuid] = (kind, _net(item), item)
    return found


class Watch:
    """One board edit's watch: the nets as the block began, the nets the block asked for, and the check at its
    save."""

    def __init__(self) -> None:
        #: The nets KiCad held for the watched items as the block began, by uuid.
        self.began: dict[str, str | None] = {}
        #: The nets the block gave items, by uuid: what each should be saved with.
        self.asked: dict[str, str | None] = {}

    def board(self, board: Any) -> Any:
        """KiPy's open ``board``, its ``create_items`` and ``update_items`` noting the nets they ask for, and the nets
        KiCad holds for its items now, as the block begins."""
        from kicode.board import Board  # pyrefly: ignore[missing-import] - the kicad extra

        watch = self

        class WatchedBoard(Board):  # pyrefly: ignore[invalid-inheritance]
            """KiPy's Board, the nets the block gives its items noted for the check at the save (``_drift``);
            ``net_changes``, after the block, the items whose net KiCad changed (:class:`NetChange`)."""

            net_changes: tuple[NetChange, ...] = ()

            def create_items(self, items: Any) -> Any:
                made = super().create_items(items)
                for item in made:  # what KiCad made, with the net the block asked for, before it connects them
                    uuid = _uuid(item)
                    if uuid is not None and hasattr(item, "net"):
                        watch.asked[uuid] = _net(item)
                return made

            def update_items(self, items: Any) -> Any:
                sent = [items] if not isinstance(items, (list, tuple)) else list(items)
                carrying = [item for item in sent if hasattr(item, "net") and _uuid(item) is not None]
                held = {}
                if carrying:  # the nets KiCad holds for them now: a net sent back as it was read is not asked for
                    held = {_uuid(item): _net(item) for item in super().get_items_by_id([item.id for item in carrying])}
                for item in carrying:
                    uuid = _uuid(item)
                    if uuid in held and _net(item) != held[uuid]:
                        watch.asked[uuid] = _net(item)
                return super().update_items(items)

        watched = WatchedBoard(board.client, board.document)
        self.began = {uuid: net for uuid, (_kind, net, _item) in _watched(watched).items()}
        return watched

    def check(self, board: Any) -> list[NetChange]:
        """The items of the open ``board``, as KiCad holds them at the save, whose net KiCad changed (:meth:`moved`),
        each with the pad it overlaps or the moved item it is joined to."""
        now = _watched(board)
        moved = self.moved(now, {_net(pad) for pad in board.get_pads()})
        return _explained(board, moved, now) if moved else []

    def moved(self, now: dict[str, tuple[str, str | None, Any]],
              pads: set[str | None]) -> list[tuple[str, str, str | None]]:
        """Of the items ``now`` holds (``{uuid: (kind, net, item)}``), each saved on another net than the block asked
        for, else than it had as the block began: ``(uuid, was, now)``. A net no item and none of ``pads``' nets
        carries any more was renamed or removed whole, and moves nothing."""
        carried = {net for _kind, net, _item in now.values()} | pads
        moved = []
        for uuid, (_kind, net, _item) in now.items():
            if uuid in self.asked:
                meant = self.asked[uuid]
            elif uuid in self.began:
                meant = self.began[uuid]
            else:
                continue  # made by KiCad itself
            if meant is None or net == meant or meant not in carried:
                continue  # no net to lose, or a net renamed or removed whole
            moved.append((uuid, meant, net))
        return moved


def _explained(board: Any, moved: list[tuple[str, str, str | None]], now: dict[str, tuple[str, str | None, Any]]
               ) -> list[NetChange]:
    """Each moved item with the pad of its new net its copper overlaps, else a moved item KiCad connects it to."""
    from kicode.board_types import Pad  # pyrefly: ignore[missing-import] - the kicad extra
    from kicode.proto.board.board_types_pb2 import BoardLayer  # pyrefly: ignore[missing-import] - the kicad extra

    copper = [layer for layer in board.get_enabled_layers() if BoardLayer.Name(layer).endswith("_Cu")]
    parts = {_uuid(footprint): footprint.reference_field.text.value for footprint in board.get_footprints()}
    ids = {uuid for uuid, *_rest in moved}
    changes = []
    for uuid, meant, net in moved:
        kind, _net_, item = now[uuid]
        joined_to = board.get_connected_items(item)
        pads = sorted((pad for pad in joined_to if isinstance(pad, Pad) and _net(pad) == net),
                      key=lambda pad: (parts.get(_part(pad), ""), pad.number))
        pad = next((pad for pad in pads if _overlaps(board, item, kind, pad, copper)), None)
        joined = None if pad is not None else next(
            (other for other in sorted(filter(None, map(_uuid, joined_to))) if other in ids and other != uuid), None)
        changes.append(NetChange(kind=kind, id=uuid, ref=f"#{kind}:{uuid}", was=meant, now=net,
                                 pad=f"#{parts.get(_part(pad), '?')}.{pad.number}" if pad is not None else None,
                                 joined=f"#{now[joined][0]}:{joined}" if joined else None))
    return sorted(changes, key=lambda change: (change.pad is None, change.kind != "via", change.id))


def _overlaps(board: Any, item: Any, kind: str, pad: Any, copper: list[int]) -> bool:
    """Whether ``item``'s copper lies over ``pad`` on a copper layer both are on, by KiCad's own hit tests: a via's
    disc on the pad, a track's ends or its middle on it, a shape over the pad's centre, a zone's fill there."""

    def present(padstack: Any) -> set[int]:
        found = board.check_padstack_presence_on_layers(padstack, copper)
        return {layer for layer, there in next(iter(found.values()), {}).items() if there}

    layers = present(item) if kind == "via" else set(item.layers) if kind == "zone" else {item.layer}
    if not layers & present(pad):
        return False
    if kind == "via":
        return board.hit_test(pad, item.position, int(item.diameter) // 2)
    if kind == "track":
        ends = [item.start, item.end, *([item.mid] if hasattr(item, "mid") else [])]
        return any(board.hit_test(pad, end, int(item.width) // 2) for end in ends) or board.hit_test(item, pad.position)
    if kind == "zone":  # a zone's hit test is its outline's edge: its fill is looked at here
        point = (pad.position.x, pad.position.y)
        return any(_inside(point, [(node.point.x, node.point.y) for node in polygon.outline.nodes])
                   for layer in layers & present(pad) for polygon in item.filled_polygons.get(layer, ()))
    return board.hit_test(item, pad.position)


def _inside(point: tuple[int, int], ring: list[tuple[int, int]]) -> bool:
    """Even-odd: whether ``point`` lies inside the closed ``ring``."""
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in zip(ring, ring[-1:] + ring[:-1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def say(changes: list[NetChange], board: str) -> None:
    """Each change, a warning line on stderr."""
    for change in changes:
        print(change.line(board), file=sys.stderr)
