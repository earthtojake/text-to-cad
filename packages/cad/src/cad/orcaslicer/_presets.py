"""OrcaSlicer's presets read where OrcaSlicer keeps them, each merged with every parent and include.

OrcaSlicer stores a preset as its differences from a parent (``inherits``), and Bambu presets can also
``include`` template presets whose settings sit between the parent and the preset's own. Its command line
neither fills those settings in nor reads compatibility conditions: it slices with defaults, or refuses the
process as incompatible. What is here finds the presets (``roots``, ``index``), the one file a name means
(``locate``) and a preset merged with every parent and include (``merged``). It reads JSON files and nothing
else. The standard library alone.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from cad._internal.refused import ArgumentRefused

KINDS = ("machine", "process", "filament")
# The deepest parent/include nesting followed: a preset whose chain goes on past it is refused, never looped over.
_DEEPEST = 20

#: Each preset's files by ``(kind, name)``, several where vendors ship a preset of one name.
Index = dict[tuple[str, str], list[Path]]


def roots(extra: list[str]) -> list[Path]:
    """Where presets live, most specific first: given folders, the user's own, Orca's copies, the app's."""
    home = Path.home()
    data_dirs = [home / "Library" / "Application Support" / "OrcaSlicer",
                 Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "OrcaSlicer"]
    if os.environ.get("APPDATA"):
        data_dirs.append(Path(os.environ["APPDATA"]) / "OrcaSlicer")
    # The Flathub build keeps its config under the sandbox's own XDG_CONFIG_HOME
    # (current app id, then the id it had before OrcaSlicer 2.3.2).
    for app_id in ("com.orcaslicer.OrcaSlicer", "io.github.softfever.OrcaSlicer"):
        data_dirs.append(home / ".var" / "app" / app_id / "config" / "OrcaSlicer")
    found = [Path(folder) for folder in extra]
    found += [data / "user" for data in data_dirs] + [data / "system" for data in data_dirs]
    found += app_profiles()
    return [root for root in found if root.is_dir()]


def app_profiles() -> list[Path]:
    """The profiles the app itself ships: in its macOS bundle, and its Windows install."""
    return [Path("/Applications/OrcaSlicer.app/Contents/Resources/profiles"),
            Path(os.environ.get("ProgramFiles") or r"C:\Program Files") / "OrcaSlicer" / "resources" / "profiles"]


def read(path: Path) -> dict:
    # Some vendors' files start with a UTF-8 byte-order mark (Snapmaker's fdm_process_common.json).
    return json.loads(path.read_text(encoding="utf-8-sig"))


def index(folders: list[Path]) -> tuple[Index, set[tuple[str, str]]]:
    """Every preset under ``folders`` by kind and name, and those a person can select (a parent alone, with
    ``instantiation`` false, is not). A file that fails to read is said on stderr and left out."""
    found: Index = {}
    selectable: set[tuple[str, str]] = set()
    for root in folders:
        for path in sorted(root.rglob("*.json")):
            try:
                data = read(path)
            except (OSError, ValueError) as error:
                # A file left out may be another preset's parent, which would then come from another vendor.
                print(f"Skipped {path}: {error}", file=sys.stderr)
                continue
            if isinstance(data, dict) and data.get("type") in KINDS and isinstance(data.get("name"), str):
                key = (data["type"], data["name"])
                found.setdefault(key, []).append(path)
                if data.get("instantiation") != "false":
                    selectable.add(key)
    return found, selectable


def unread_caches(folders: list[Path]) -> str:
    """Why a preset can be missing though OrcaSlicer has it: from 2.5, OrcaSlicer ships each vendor's system presets
    as one binary cache (``<vendor>.opc``) and no preset JSON files, and this reads JSON alone. A sentence naming
    the caches under ``folders``, or "" where there are none."""
    caches = [path for root in folders for path in sorted(root.rglob("*.opc")) if path.is_file()]
    if not caches:
        return ""
    more = f" and {len(caches) - 1} more" if len(caches) > 1 else ""
    return (f" OrcaSlicer 2.5 and later keeps its system presets in binary caches ({caches[0]}{more}), which cad "
            "does not read: give a folder of complete preset JSON files with --profiles, or open the model in the "
            "OrcaSlicer app.")


def shared_path_depth(a: Path, b: Path) -> int:
    """Compare resolved paths; different Windows drives have no shared parent."""
    try:
        return len(Path(os.path.commonpath([a.resolve(), b.resolve()])).parts)
    except ValueError:
        return 0


def locate(found: Index, kind: str, ref: str, printer: tuple[str, Path] | None = None) -> Path:
    """The file of a preset given by file or by name. Several vendors can ship a preset of one name
    (``Generic PETG``): with a printer (its name and file), take the one that lists it as compatible,
    else the one nearest its file."""
    path = Path(ref).expanduser()
    if path.is_file():
        return path
    if (kind, ref) not in found:
        raise ArgumentRefused(f"No {kind} preset named {ref!r}; list them with cad orcaslicer presets {kind}.")
    candidates = found[(kind, ref)]
    if printer is None or len(candidates) == 1:
        return candidates[0]
    name, printer_path = printer
    return max(candidates, key=lambda candidate: (name in (read(candidate).get("compatible_printers") or []),
                                                  shared_path_depth(candidate, printer_path)))


def merged(found: Index, kind: str, ref: str, printer: tuple[str, Path] | None = None) -> tuple[dict, str]:
    """The preset merged with every parent and include, and the selectable system preset it comes from.

    Bambu Studio builds a preset from its ``inherits`` parent first, then each ``include`` preset in order,
    then the preset's own keys; a parent or an include can itself inherit and include. An include that
    cannot be found is refused: slicing without it can keep another printer's G-code, with no error.
    """
    path = locate(found, kind, ref, printer)
    layers: list[dict] = []

    def nearest(name: str, beside: Path) -> Path | None:
        candidates = found.get((kind, name))
        if not candidates:
            return None
        # A preset of the same name can exist under several vendors: take the one nearest the preset naming it.
        return max(candidates, key=lambda candidate: shared_path_depth(candidate, beside))

    def expand(preset_path: Path, depth: int, active: tuple[Path, ...]) -> dict:
        preset = read(preset_path)
        if depth > _DEEPEST or preset_path in active:
            raise ArgumentRefused(f"Can't resolve {kind} preset {preset.get('name')!r}: its parents and "
                                  "includes do not end.")
        active = (*active, preset_path)
        parent = preset.get("inherits")
        if parent:
            parent_path = nearest(parent, preset_path) if isinstance(parent, str) else None
            if parent_path is None or parent_path in active or depth >= _DEEPEST:
                raise ArgumentRefused(f"Can't resolve parent {parent!r} of {kind} preset "
                                      f"{preset.get('name')!r}.")
            expand(parent_path, depth + 1, active)
        includes = preset.get("include") or []
        if not isinstance(includes, list):
            raise ArgumentRefused(f"Can't resolve include {includes!r} of {kind} preset "
                                  f"{preset.get('name')!r}.")
        for include in includes:
            include_path = nearest(include, preset_path) if isinstance(include, str) else None
            if include_path is None or include_path in active or depth >= _DEEPEST:
                raise ArgumentRefused(f"Can't resolve include {include!r} of {kind} preset "
                                      f"{preset.get('name')!r}.")
            expand(include_path, depth + 1, active)
        layers.append(preset)
        return preset

    first = expand(path, 0, ())
    whole: dict = {}
    for layer in layers:
        whole.update(layer)
    # The includes are in: a complete preset must not ask the slicer to apply them again.
    whole.pop("include", None)
    system = next((layer["name"] for layer in reversed(layers)
                   if layer.get("from") == "system" and layer.get("instantiation") == "true"), first["name"])
    return whole, system
