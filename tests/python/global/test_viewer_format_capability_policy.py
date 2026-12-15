"""Viewer format-identity checks may only go DOWN.

The viewer renders every format through one shared component stack, but historically
gated every feature per format with identity checks (``renderFormat === RENDER_FORMAT.X``,
``isMeshRenderFormat(...)``, the ``xxxMode`` boolean piles). Each one is a place a new
format must be hand-added and a place an improvement fails to reach the other formats.
That is not hypothetical: the Orbit button was gated off per format independently and
had to be fixed twice, and one format grew a parallel export route to an endpoint the
server does not implement.

The fix is the page's half of each document type (``packages/ui/src/renderers/<view>/view.js``):
a view names the types it draws by their ids and says what
its view offers and what icon a list draws, so code asks *what a view says*, not *what a file
is*. This test ratchets the old pattern downward in EVERY renderer so it cannot grow back --
without it the count creeps up again one feature at a time and the unification silently rots.

If this test fails because you ADDED an identity check: say it in the type's view instead. If
you genuinely removed some, lower the budget in the same commit.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
UI_ROOT = REPO_ROOT / "packages" / "ui" / "src"
RENDERERS_ROOT = UI_ROOT / "renderers"
# Every renderer, one a view: each draws the types its view names, taken by the registry's extensions.
RENDERERS = ("board", "dxf", "field", "mesh", "robot", "schematic", "xbf")

# Every remaining identity check is a unification candidate. Lower these as phases land;
# never raise them.
#
# 13 -> 0. Every check was the retired STEP renderer asking whether an entry was a STEP,
# inside a renderer whose registry match already guaranteed it. The renderer that shows a
# STEP now, the engine document's, is held to the same: at 0 this is a regression gate, and
# one reappearing check fails it.
#
# The same 0 holds every other renderer now (a mesh file's, a drawing's, a robot's, a board's, a
# schematic's, a field's): none asked when the sweep was widened to them.
MAX_RENDER_FORMAT_CHECKS = 0
MAX_FORMAT_PREDICATE_CALLS = 0

RENDER_FORMAT_MEMBER = re.compile(r"RENDER_FORMAT\.[A-Z][A-Z0-9_]*\b")
FORMAT_PREDICATE = re.compile(r"\b(?:isMeshRenderFormat|isRobotRenderFormat)\s*\(")
# What a registration read a file's type by before its view named it: a pattern over a file's name, a test of
# its own (``matches``), and the one rule that asked a kind's name what its view offers.
NAME_PATTERN = re.compile(r"/[^/\n]*\\\.[^/\n]*\$/i?")
OWN_MATCH = re.compile(r"\bmatches\s*:")
KIND_RULE = re.compile(r"\bviewFeaturesForKind\b")


def _client_sources() -> list[Path]:
    paths: list[Path] = []
    for renderer in RENDERERS:
        for suffix in ("*.js", "*.jsx", "*.ts", "*.tsx"):
            for path in (RENDERERS_ROOT / renderer).rglob(suffix):
                if ".test." in path.name:
                    continue
                paths.append(path)
    return sorted(paths)


def _count(pattern: re.Pattern[str]) -> tuple[int, dict[str, int]]:
    total = 0
    by_file: dict[str, int] = {}
    for path in _client_sources():
        hits = len(pattern.findall(path.read_text(encoding="utf-8")))
        if hits:
            by_file[path.relative_to(RENDERERS_ROOT).as_posix()] = hits
            total += hits
    return total, by_file


class ViewerFormatCapabilityPolicyTest(unittest.TestCase):
    def test_render_format_identity_checks_do_not_grow(self) -> None:
        total, by_file = _count(RENDER_FORMAT_MEMBER)
        worst = sorted(by_file.items(), key=lambda item: -item[1])[:8]
        self.assertLessEqual(
            total,
            MAX_RENDER_FORMAT_CHECKS,
            "viewer client gained RENDER_FORMAT identity checks "
            f"({total} > {MAX_RENDER_FORMAT_CHECKS}). Gate on a capability from "
            "the type's view (renderers/<view>/view.js) instead of on the format's identity. "
            f"Heaviest files: {worst}",
        )

    def test_format_predicate_calls_do_not_grow(self) -> None:
        total, by_file = _count(FORMAT_PREDICATE)
        self.assertLessEqual(
            total,
            MAX_FORMAT_PREDICATE_CALLS,
            "viewer client gained isMeshRenderFormat/isRobotRenderFormat calls "
            f"({total} > {MAX_FORMAT_PREDICATE_CALLS}). These are format-identity tests; "
            f"use a capability instead. Files: {sorted(by_file.items())}",
        )

    def test_budgets_are_tight(self) -> None:
        """A budget far above the real count stops ratcheting anything."""
        render_total, _ = _count(RENDER_FORMAT_MEMBER)
        predicate_total, _ = _count(FORMAT_PREDICATE)
        self.assertGreaterEqual(
            render_total,
            MAX_RENDER_FORMAT_CHECKS - 10,
            "RENDER_FORMAT budget is stale — lower MAX_RENDER_FORMAT_CHECKS to "
            f"{render_total} to lock in the removals.",
        )
        self.assertGreaterEqual(
            predicate_total,
            MAX_FORMAT_PREDICATE_CALLS - 5,
            "predicate budget is stale — lower MAX_FORMAT_PREDICATE_CALLS to "
            f"{predicate_total} to lock in the removals.",
        )

    def test_shared_shell_components_are_capability_driven(self) -> None:
        """The three components every format flows through must stay identity-free.

        These are the shell: if they start branching on format identity again, every
        feature added to one format stops reaching the others.
        """
        # Every renderer: its surface, scene, tree and panels show the types its view names, so
        # there is no format left for them to ask about. The sweep is asserted non-empty for
        # each: a renamed directory would otherwise match nothing and pass in silence.
        renderer_sources = _client_sources()
        for renderer in RENDERERS:
            swept = [path for path in renderer_sources if (RENDERERS_ROOT / renderer) in path.parents]
            self.assertGreater(len(swept), 5, f"swept no sources of the {renderer} renderer: did the directory move?")
        for path in (
            *renderer_sources,
            # The registry, which takes a file by its view's types.
            UI_ROOT / "file-viewer/registry.ts",
            # The file list's icons: a per-format cascade was a place a new format inherited
            # the wrong icon.
            UI_ROOT / "file-viewer/navigation/entryIconKind.js",
            UI_ROOT / "file-viewer/navigation/icons.jsx",
            # The SHARED search of every document, and the file source — drawn by every app
            # alike, so a format check in either is a format one app lists and another does not.
            UI_ROOT / "search/DocumentSearch.tsx",
            UI_ROOT / "search/searchRows.ts",
            UI_ROOT / "cad-viewer/catalog.ts",
        ):
            source = path.read_text(encoding="utf-8")
            relative = path.relative_to(REPO_ROOT).as_posix()
            self.assertEqual(
                RENDER_FORMAT_MEMBER.findall(source),
                [],
                f"{relative} must gate on capabilities, not RENDER_FORMAT identity",
            )
            self.assertEqual(
                FORMAT_PREDICATE.findall(source),
                [],
                f"{relative} must gate on capabilities, not format predicates",
            )

    def test_every_renderer_takes_its_files_by_its_view_s_types(self) -> None:
        """A registration is its view's facts: the types by their ids, never a pattern over a file's name or a
        test of its own, and what a view offers is the view's to say, never a rule that asks a kind's name."""
        for renderer in RENDERERS:
            view = RENDERERS_ROOT / renderer / "view.js"
            registration = RENDERERS_ROOT / renderer / "index.ts"
            self.assertTrue(view.is_file(), f"the {renderer} renderer has no view.js: the page's half of its types")
            said = view.read_text(encoding="utf-8")
            for fact in ("types:", "priority:", "features:", "icon:"):
                self.assertIn(fact, said, f"{renderer}/view.js does not say its {fact[:-1]}")
            self.assertIn("./view.js", registration.read_text(encoding="utf-8"), f"{renderer}/index.ts")
            for path in (view, registration):
                source = path.read_text(encoding="utf-8")
                relative = path.relative_to(REPO_ROOT).as_posix()
                self.assertEqual(NAME_PATTERN.findall(source), [], f"{relative} reads a file's type from its name")
                self.assertEqual(OWN_MATCH.findall(source), [], f"{relative} says what it takes by a test of its own")
        for root in (UI_ROOT, REPO_ROOT / "packages" / "core" / "src"):
            for suffix in ("*.js", "*.jsx", "*.ts", "*.tsx"):
                for path in root.rglob(suffix):
                    self.assertEqual(KIND_RULE.findall(path.read_text(encoding="utf-8")), [],
                                     f"{path.relative_to(REPO_ROOT).as_posix()} asks a kind's name what its view offers")


if __name__ == "__main__":
    unittest.main()
