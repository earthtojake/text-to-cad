from __future__ import annotations

import re
import unittest

from tests.python.support.paths import repo_path


class KinetiCADSkillStructureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.skill_root = repo_path("skills", "kineticad")
        self.page = (self.skill_root / "SKILL.md").read_text(encoding="utf-8")

    def test_skill_md_exists_with_required_frontmatter(self) -> None:
        head = self.page.split("---", 2)
        self.assertEqual(3, len(head), "SKILL.md must open with YAML frontmatter")
        self.assertIn("name: kineticad", head[1])
        self.assertRegex(head[1], r"description:\s*\S", "description frontmatter must be non-empty")

    def test_agents_openai_yaml_exists(self) -> None:
        agent_file = self.skill_root / "agents" / "openai.yaml"
        self.assertTrue(agent_file.is_file(), "agents/openai.yaml must exist")
        self.assertGreater(agent_file.read_text(encoding="utf-8").strip(), "")

    def test_the_skill_holds_no_code(self) -> None:
        # The skill is instructions alone: the check is the cad CLI's, the service is reached with curl.
        files = sorted(path.relative_to(self.skill_root).as_posix() for path in self.skill_root.rglob("*")
                       if path.is_file() and path.suffix not in (".md", ".yaml") and path.name != "LICENSE")
        self.assertEqual(files, [])

    def test_orders_need_the_person_s_yes(self) -> None:
        # The order request is the one step that sends personal data and asks a shop for work.
        order = self.page.split("## Order it", 1)[1].split("\n## ", 1)[0]
        self.assertIn("said yes", order)
        self.assertIn("/order", order)
        self.assertNotIn("/order", self.page.split("## Order it", 1)[0])

    def test_every_material_maps_to_a_cnc_check_material(self) -> None:
        rows = re.findall(r"^\| `([a-z0-9-]+)`[^|]*\| `([a-z]+)` \|", self.page, re.M)
        self.assertEqual([service for service, _ in rows],
                         ["aluminum-6061", "aluminum-7075", "steel-1045", "stainless-304", "acetal"])


if __name__ == "__main__":
    unittest.main()
