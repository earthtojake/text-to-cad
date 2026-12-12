"""What is supported is answered in one place (``cad._service.support``), and the page of it is that function
written out.

``supported(surface, backend, document_type, operation)`` answers yes, or the sentence that refuses it, from four
things the code says once each: the type implements the operation, the backend has the feature it needs there, the
backend keeps the type, the surface offers it on that backend. Held here: each of the four refuses by its own rule
and in its own words; the lists that used to be written beside it are read from it (the verbs a link is run by, the
tools each server lists, the refusal of a push); the features a page reads are the ones it is decided by; and
``docs/design/support-matrix.generated.md`` is ``as_markdown``'s text.
"""

from __future__ import annotations

import re
import unittest

from tests.python.support.paths import add_repo_path, repo_path

add_repo_path("packages/cad/src")

from cad import registry  # noqa: E402
from cad._cli import remote  # noqa: E402
from cad._mcp import catalog  # noqa: E402
from cad._service import support, wire  # noqa: E402
from cad._service.support import OPERATIONS, supported  # noqa: E402

MATRIX = repo_path("docs", "design", "support-matrix.generated.md")
WORKSPACE = repo_path("packages", "core", "src", "client", "workspace.js")
_KEPT = ("a model (.xbf), a STEP (.step, .stp), an STL (.stl), a 3MF (.3mf), a GLB (.glb) and a DXF (.dxf)")


class Supported(unittest.TestCase):
    def test_each_of_the_four_refuses_by_its_own_rule_in_its_own_words(self) -> None:
        self.assertTrue(supported("cli", "local", "urdf", "snapshot"))
        self.assertEqual(supported("cli", "local", "step", "inspect"), support.Support())
        for asked, rule, refusal in (
                # The surface offers none of it, or offers it of the other backend's documents alone.
                (("mcp", "local", None, "fea"), "offers", "cad fea is not offered by the MCP tools: the CLI has it"),
                (("cli", "hosted", "step", "fea"), "offers",
                 "cad fea takes a file of this computer's, which it solves here"),
                (("cli", "local", None, "push"), "offers", "cad push is the hosted service's alone"),
                (("viewer", "local", "step", "inspect"), "offers",
                 "cad inspect is not offered by the viewer: the CLI and MCP tools have it"),
                # The backend keeps none of the type.
                (("cli", "hosted", "urdf", "push"), "keeps", f"a URDF stays on this computer: the remote keeps {_KEPT}"),
                (("viewer", "hosted", "gsl", "view"), "keeps",
                 f"a GSL model stays on this computer: the remote keeps {_KEPT}"),
                # The type has no such operation: said with the types the backend keeps that have.
                (("mcp", "hosted", "stl", "inspect"), "implements",
                 "an STL has no inspect: cad inspect takes a model, a STEP, a GLB or a DXF"),
                (("viewer", "local", "dxf", "save as"), "implements",
                 "a DXF has no save as: save as takes a model, a STEP, an STL, a GLB or a 3MF"),
                # The backend has none of the feature it needs.
                (("viewer", "hosted", "xbf", "preview"), "feature",
                 "preview needs a model built at other values of its parameters, which the hosted service has none of"),
                (("app", "hosted", "step", "open in"), "feature",
                 "open in needs the apps a computer opens a document's files in, which the hosted service has none of")):
            with self.subTest(asked=asked):
                answer = supported(*asked)
                self.assertFalse(answer)
                self.assertEqual((answer.rule, answer.refusal), (rule, refusal))
                self.assertTrue(answer.refusal.endswith(answer.clause))

    def test_a_service_says_the_features_it_has_for_whoever_asks(self) -> None:
        self.assertTrue(supported("mcp", "hosted", "step", "inspect"))
        answer = supported("mcp", "hosted", "step", "inspect", has=("account",))  # a deployment with no CAD functions
        self.assertEqual((answer.rule, answer.refusal),
                         ("feature", "cad inspect needs CAD work run as tasks, which the hosted service has none of"))
        self.assertTrue(supported("viewer", "local", "xbf", "preview", has=("previews",)))
        self.assertFalse(supported("viewer", "local", "xbf", "preview", has=()))

    def test_a_type_is_named_by_its_id_an_alias_or_the_kind_the_api_names_it_by_and_nothing_else_is_asked(self) -> None:
        self.assertEqual(supported("cli", "hosted", "3mf", "inspect"), supported("cli", "hosted", "threemf", "inspect"))
        for asked in (("shell", "local", None, "view"), ("cli", "cloud", None, "view"), ("cli", "local", None, "mill"),
                      ("cli", "local", "obj", "view")):
            with self.subTest(asked=asked), self.assertRaises(ValueError):
                supported(*asked)

    def test_every_operation_names_surfaces_backends_and_features_that_are(self) -> None:
        for found in OPERATIONS.values():
            with self.subTest(operation=found.name):
                self.assertTrue(found.offers)
                self.assertLessEqual(set(found.offers), set(support.SURFACES))
                self.assertEqual(set(found.needs), set(support.BACKENDS))
                self.assertLessEqual({backend for on in found.offers.values() for backend in on},
                                     set(support.BACKENDS))
                self.assertLessEqual({feature for feature in found.needs.values() if feature}, set(wire.FEATURES))
        # Every verb on a file is an operation, of the types the registry gives it.
        self.assertLessEqual(set(registry.VERBS), set(OPERATIONS))
        for verb in registry.VERBS:
            for entry in registry.DOCUMENT_TYPES.values():
                self.assertEqual(bool(supported("cli", "local", entry.id, verb)),
                                 registry.operation_for(verb, entry.id) is not None, (verb, entry.id))

    def test_the_lists_written_beside_it_are_read_from_it(self) -> None:
        self.assertEqual(remote.VERBS, ("inspect", "snapshot", "export", "dfm"))
        self.assertEqual(catalog.VERBS, ("build", "inspect", "snapshot", "export", "dfm", "list", "delete", "push",
                                         "clone"))
        self.assertEqual(catalog.LOCAL_ONLY, {"build", "list", "delete", "push", "clone"})
        self.assertEqual([entry["name"] for entry in catalog.listed("hosted")],
                         [f"cad_{verb}" for verb in remote.VERBS])
        self.assertEqual(dict(support.HERE), {"snapshot": ("--out",), "export": ("--as",)})
        self.assertEqual(support.offered("cli", "hosted"),
                         ("view", "build", "inspect", "snapshot", "export", "dfm", "list", "delete", "push", "clone"))
        self.assertEqual(support.offered("viewer", "hosted"), ("view", "list", "delete", "save as"))
        self.assertEqual(support.offered("viewer", "local"),
                         ("view", "list", "delete", "save as", "preview", "open in"))
        self.assertEqual(support.offered("app", "local"), support.offered("viewer", "local"))

    def test_a_page_reads_the_features_it_is_decided_by(self) -> None:
        # The page offers what GET /api/server's features say (``featuresOf``): the same keys, in the same order.
        found = re.search(r"^const FEATURES = Object\.freeze\(\[([^\]]*)\]\);$", WORKSPACE.read_text(encoding="utf-8"),
                          re.MULTILINE)
        self.assertEqual(re.findall(r"'([A-Za-z]+)'", found.group(1)), [key for key, _of in wire.FEATURES.values()])
        self.assertEqual({name for names in support.MAY_HAVE.values() for name in names}, set(wire.FEATURES))

    def test_the_matrix_is_the_function_written_out(self) -> None:
        self.assertEqual(support.as_markdown(), MATRIX.read_text(encoding="utf-8"),
                         "regenerate: scripts/generated/regenerate.py")
        said = support.as_markdown()
        for entry in registry.DOCUMENT_TYPES.values():
            self.assertIn(f"| {entry.title} |", said)
        for found in OPERATIONS.values():
            self.assertIn(f"| `{found.command or found.name}` | {found.said} |", said)
        self.assertIn('"cad fea takes a file of this computer\'s, which it solves here"', said)


if __name__ == "__main__":
    unittest.main()
