import unittest
from urllib.parse import unquote, urlsplit

from cad.engine.refs import occurrence_refs, reference_fragment, reference_fragments


class ReferenceLinks(unittest.TestCase):
    def test_same_document_address_and_escaped_fragments(self):
        base = "http://127.0.0.1:3245/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab?token=example"
        refs = ['inlet/"M3/M4 screw".2', "Upper plate (Ø40)", "spring"]
        fragments = reference_fragments(refs)
        self.assertEqual(len(fragments), 3)
        for ref, fragment in fragments.items():
            self.assertEqual((base + fragment).split("#")[0], base)
            self.assertEqual(unquote(urlsplit(base + fragment).fragment), "select=" + ref)
            self.assertNotIn("token", fragment)
        self.assertEqual(fragments[refs[0]], "#select=inlet%2F%22M3%2FM4%20screw%22.2")
        self.assertEqual(fragments[refs[1]], "#select=Upper%20plate%20%28%C3%9840%29")
        self.assertEqual(reference_fragment("spring"), "#select=spring")

    def test_all_occurrences_without_topology_or_fixed_limit(self):
        children = [{"name": f"part {i}", "prototype": i, "instance": i} for i in range(80)]
        structure = {"tree": {"name": "valve", "children": children}}
        self.assertEqual(occurrence_refs(structure), ["valve", *[row["name"] for row in children]])
