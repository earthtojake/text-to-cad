"""A GSL model's sliders saved from the page (``POST /api/v1/documents/gsl/<id>/parameters``), against a real
launched server, and the rules of what a slider is and how its number is written (``cad_server.viewer.
field_parameters``).

Every model is written fresh into a temporary folder. Where omega-core's gsl runs, the sliders found here are held
to the ones gsl finds in the same files (``AsGslReadsThem``).
"""

from __future__ import annotations

import hashlib
import http.client
import importlib.util
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from cad_server.viewer import handler as handler_module
from cad_server.viewer.field_parameters import FieldParameterRefused, sliders, write_parameters
from cad_server.viewer.http_app import create_cad_app

BALL = "@scene(40)\n@range(2.0, 15.0)\nr = 8.0;\nreturn length(p) - r;\n"
# Two sliders and what is not one: the same line as its range, a negative value, comments and blank lines between,
# an expression, a function's body, and a name assigned with no range before it.
MANY = """@scene(40)
// a ball and a shell
@range(2.0, 15.0)
r = 8.0; // radius

@range(-1, 1) /* the offset */
  dx = -0.25;
@range(0.0, 1.0)
twice = 0.25 * 2.0;
shell(q) {
  inner = 0.5;
  return abs(length(q) - r) - inner;
}
plain = 3.0;
@range(0.5, 4.0)

// the wall
wall = 1;
return min(shell(p - [dx, 0.0, 0.0]), length(p) - plain - wall);
"""


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Sliders(unittest.TestCase):
    def test_a_slider_is_a_top_level_number_literal_a_range_stands_before(self) -> None:
        found = {slider.name: slider for slider in sliders(MANY)}
        self.assertEqual(list(found), ["r", "dx", "wall"])
        self.assertEqual([(s.minimum, s.maximum, s.value) for s in found.values()], [(2, 15, 8), (-1, 1, -0.25), (0.5, 4, 1)])
        # The literal's place is its characters, a minus sign included.
        self.assertEqual([MANY[s.start:s.end] for s in found.values()], ["8.0", "-0.25", "1"])

    def test_numbers_are_read_as_gsl_writes_them(self) -> None:
        for literal, value in (("8.", 8.0), (".5", 0.5), ("1e1", 10.0), ("1.5E-1", 0.15)):
            with self.subTest(literal=literal):
                [slider] = sliders(f"@range(0, 20)\nr = {literal};\nreturn length(p) - r;\n")
                self.assertEqual(slider.value, value)

    def test_a_slider_counts_where_its_ends_and_value_are_written_as_whole_numbers(self) -> None:
        for text, integer in (("@range(6, 40)\nteeth = 20;", True), ("@range(-4, 4)\nn = -2;", True),
                              ("@range(6.0, 40)\nteeth = 20;", False), ("@range(6, 40)\nteeth = 20.0;", False),
                              ("@range(6, 4e1)\nteeth = 20;", False), ("@range(2.0, 15.0)\nr = 8.0;", False)):
            with self.subTest(text=text):
                [slider] = sliders(f"{text}\nreturn length(p) - 1.0;\n")
                self.assertIs(slider.integer, integer)


COUNTS = "@scene(40)\n@range(6, 40)\nteeth = 20;\n@range(2.0, 15.0)\nr = 8.0;\nreturn length(p) - r - teeth * 0.01;\n"


class WritesCounts(unittest.TestCase):
    def test_a_whole_value_of_a_whole_number_slider_is_written_as_a_whole_number(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "gear.gsl"
            model.write_text(COUNTS, encoding="utf-8")
            answer = write_parameters(model, {"teeth": 21, "r": 9}, sha(COUNTS))
            text = model.read_text(encoding="utf-8")
            self.assertIn("teeth = 21;", text)
            self.assertIn("r = 9.0;", text)
            self.assertEqual(answer["written"][0], {"name": "teeth", "from": 20.0, "to": 21.0, "file": "gear.gsl"})
            # A value that is not whole is written as a number with a point: the slider no longer counts.
            write_parameters(model, {"teeth": 21.5}, sha(text))
            after = model.read_text(encoding="utf-8")
            self.assertIn("teeth = 21.5;", after)
            self.assertFalse(sliders(after)[0].integer)


class Writes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.model = Path(self._tmp.name) / "many.gsl"
        self.model.write_text(MANY, encoding="utf-8")

    def refused(self, values, expected=None) -> FieldParameterRefused:
        with self.assertRaises(FieldParameterRefused) as caught:
            write_parameters(self.model, values, sha(MANY) if expected is None else expected)
        self.assertEqual(self.model.read_text(encoding="utf-8"), MANY, "a refusal writes nothing")
        return caught.exception

    def test_only_the_literals_of_the_named_sliders_change(self) -> None:
        answer = write_parameters(self.model, {"wall": 2.5, "dx": 0.125, "r": 8}, sha(MANY))
        text = self.model.read_text(encoding="utf-8")
        self.assertEqual(text, MANY.replace("wall = 1;", "wall = 2.5;").replace("dx = -0.25;", "dx = 0.125;"))
        self.assertEqual(answer["revision"], sha(text))
        # In the file's order; a value the file already holds (r) is not written.
        self.assertEqual(answer["written"], [{"name": "dx", "from": -0.25, "to": 0.125, "file": "many.gsl"},
                                             {"name": "wall", "from": 1.0, "to": 2.5, "file": "many.gsl"}])
        self.assertEqual([path.name for path in self.model.parent.iterdir()], ["many.gsl"], "no temporary file is left")

    def test_a_value_is_written_with_a_point_and_at_most_six_decimals(self) -> None:
        write_parameters(self.model, {"r": 9, "dx": -1, "wall": 1.1234567}, sha(MANY))
        text = self.model.read_text(encoding="utf-8")
        for written in ("r = 9.0;", "dx = -1.0;", "wall = 1.123457;"):
            self.assertIn(written, text)
        self.assertEqual([(slider.name, slider.value) for slider in sliders(text)], [("r", 9), ("dx", -1), ("wall", 1.123457)])

    def test_nothing_to_change_writes_nothing(self) -> None:
        before = self.model.stat().st_mtime_ns
        self.assertEqual(write_parameters(self.model, {"r": 8.0}, sha(MANY)), {"revision": sha(MANY), "written": []})
        self.assertEqual(self.model.stat().st_mtime_ns, before)

    def test_a_file_changed_since_the_page_read_it_is_refused_409(self) -> None:
        refused = self.refused({"r": 9}, expected=sha(BALL))
        self.assertEqual((refused.status, refused.code), (409, "file_changed"))
        self.assertIn("many.gsl changed since the page read it", str(refused))

    def test_an_unknown_name_a_value_that_is_no_number_and_one_out_of_range_are_refused_400(self) -> None:
        self.assertEqual((lambda r: (r.status, r.code))(self.refused({"plain": 4})), (400, "unknown_parameter"))
        self.assertEqual(self.refused({"twice": 0.5}).code, "unknown_parameter")
        for value in (float("nan"), float("inf"), "9", True, None):
            with self.subTest(value=value):
                self.assertEqual((lambda r: (r.status, r.code))(self.refused({"r": value})), (400, "not_a_number"))
        refused = self.refused({"r": 15.5})
        self.assertEqual((refused.status, refused.code), (400, "out_of_range"))
        self.assertIn("[2, 15]", str(refused))
        # The ends are inside: gsl takes them.
        write_parameters(self.model, {"r": 15, "dx": -1}, sha(MANY))
        self.assertIn("r = 15.0;", self.model.read_text(encoding="utf-8"))


class Route(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)
        self.model = self.folder / "ball.gsl"
        self.model.write_text(BALL, encoding="utf-8")
        cache = mock.patch.dict("os.environ", {"CAD_CACHE_DIR": str(self.folder / "cache")})
        cache.start()
        self.addCleanup(cache.stop)
        app = create_cad_app(host="127.0.0.1", port=0, dist_dir="")
        server = handler_module.serve(app, "127.0.0.1", 0)
        self.port = server.server_address[1]
        app.port = self.port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, method: str, target: str, body=None, guard: bool = True):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, target, body=None if body is None else json.dumps(body).encode(),
                         headers={"x-cad-viewer": "1"} if guard else {})
            response = conn.getresponse()
            return response.status, json.loads(response.read() or b"null")
        finally:
            conn.close()

    def opened(self) -> str:
        status, reply = self.request("POST", "/api/v1/documents", {"path": str(self.model)})
        self.assertEqual(status, 201, reply)
        return reply["api"]

    def test_save_writes_the_file_and_answers_its_revision_and_what_changed(self) -> None:
        api = self.opened()
        # The page names the file by the revision its catalog row gives it: its bytes' sha256 (`hash`).
        [row] = self.request("GET", f"/api/v1/documents?path={self.model}")[1]["documents"]
        self.assertEqual(row["entry"]["hash"], sha(BALL))
        status, reply = self.request("POST", f"{api}/parameters", {"values": {"r": 10.5}, "expected": row["entry"]["hash"]})
        self.assertEqual(status, 200, reply)
        self.assertEqual(self.model.read_text(encoding="utf-8"), BALL.replace("8.0", "10.5"))
        self.assertEqual(reply, {"revision": sha(BALL.replace("8.0", "10.5")),
                                 "written": [{"name": "r", "from": 8.0, "to": 10.5, "file": "ball.gsl"}]})
        # The catalog reads the new bytes as the next revision.
        self.assertEqual(self.request("GET", f"/api/v1/documents?path={self.model}")[1]["documents"][0]["entry"]["hash"],
                         reply["revision"])

    def test_refusals_say_why_and_what_to_do_by_their_code(self) -> None:
        api = self.opened()
        for values, expected, status, code in (({"r": 9.0}, sha("other"), 409, "file_changed"),
                                               ({"nope": 1.0}, sha(BALL), 400, "unknown_parameter"),
                                               ({"r": 99.0}, sha(BALL), 400, "out_of_range"),
                                               ({"r": "9"}, sha(BALL), 400, "not_a_number")):
            with self.subTest(code=code):
                answered, reply = self.request("POST", f"{api}/parameters", {"values": values, "expected": expected})
                self.assertEqual((answered, reply["code"]), (status, code), reply)
                self.assertTrue(reply["error"] and reply["hint"])
        self.assertEqual(self.model.read_text(encoding="utf-8"), BALL)

    def test_a_request_of_another_shape_or_without_the_guard_is_refused(self) -> None:
        api = self.opened()
        for body in ({"values": {"r": 9.0}}, {"values": {}, "expected": sha(BALL)}, {"values": [9], "expected": sha(BALL)},
                     {"values": {"r": 9.0}, "expected": sha(BALL), "path": "/etc/passwd"}):
            with self.subTest(body=body):
                self.assertEqual(self.request("POST", f"{api}/parameters", body)[0], 400)
        self.assertEqual(self.request("POST", f"{api}/parameters", {"values": {"r": 9.0}, "expected": sha(BALL)}, guard=False)[0], 403)
        self.assertEqual(self.request("GET", f"{api}/parameters")[0], 405)
        self.assertEqual(self.model.read_text(encoding="utf-8"), BALL)


HAS_OMEGA = importlib.util.find_spec("omega_core") is not None


@unittest.skipUnless(HAS_OMEGA, "needs omega-core's gsl (cad[omega]: macOS and Linux)")
class AsGslReadsThem(unittest.TestCase):
    def test_the_sliders_found_are_the_ones_gsl_finds(self) -> None:
        from cad.omega._shader import payload

        with tempfile.TemporaryDirectory() as folder:
            for name, text in (("ball", BALL), ("many", MANY)):
                with self.subTest(model=name):
                    model = Path(folder) / f"{name}.gsl"
                    model.write_text(text, encoding="utf-8")
                    found = payload(model, Path(folder))
                    self.assertEqual([(s["name"], s["min"], s["max"], s["value"]) for s in found["sliders"]],
                                     [(s.name, s.minimum, s.maximum, s.value) for s in sliders(text)])


if __name__ == "__main__":
    unittest.main()
