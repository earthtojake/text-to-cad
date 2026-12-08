"""The verb tools' contract, as data: each ``tests/mcp/verbs/<tool>.json`` holds the tool's exchanges -- a call, then
whether it is an error, the structured content it answers, what changes from run to run masked, and the images it
answers beside it (``images``, none where it says nothing: each the picture the command wrote, byte for byte) -- and
here ``cad mcp`` answers each over stdio as the Codex app calls it, on folders of the test's own. Each answer is also the one its
command prints with ``--json`` (``catalog.command_line``), run as a person runs it: the tool is its command. The remote's
MCP server is held to the same exchanges.

The data: ``files`` are written into the test's folder first, by name; ``{work}`` in a call's arguments is that folder
(inside a JSON packet, as JSON spells it), and in an answer a path under it, with ``/`` between its names on every system. In an expected value ``"<any>"``
matches anything, and ``"<number>"``, ``"<string>"``, ``"<object>"`` and ``"<array>"`` any value of that kind.
"""

from __future__ import annotations

import base64
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from cad._mcp.catalog import command_line
from tests.python.packages.cad.mcp.stdio.test_stdio import CODEX, Stdio
from tests.python.support import viewer_service
from tests.python.support.paths import REPO_ROOT

DATA = REPO_ROOT / "tests" / "mcp" / "verbs"
WORK = "{work}"
_KINDS = {"<number>": (int, float), "<string>": (str,), "<object>": (dict,), "<array>": (list,)}


def mismatches(expected: Any, actual: Any, at: str = "$") -> list[str]:
    """Where ``actual`` is not what ``expected`` says (see the module), each by its JSON path."""
    if expected == "<any>":
        return []
    if isinstance(expected, str) and expected in _KINDS:
        kinds = _KINDS[expected]
        return [] if isinstance(actual, kinds) and not isinstance(actual, bool) else [f"{at}: {actual!r} is no {expected}"]
    if isinstance(expected, dict) and isinstance(actual, dict):
        if sorted(expected) != sorted(actual):
            return [f"{at}: keys {sorted(actual)}, expected {sorted(expected)}"]
        return [found for key in expected for found in mismatches(expected[key], actual[key], f"{at}.{key}")]
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f"{at}: {len(actual)} items, expected {len(expected)}"]
        return [found for index, pair in enumerate(zip(expected, actual)) for found in mismatches(*pair, f"{at}[{index}]")]
    return [] if expected == actual and type(expected) is type(actual) else [f"{at}: {actual!r}, expected {expected!r}"]


class VerbTools(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="cad-verbs-")))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        engine = tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)  # a short door path
        self.addCleanup(shutil.rmtree, engine, True)
        os.chmod(engine, 0o700)
        page = self.tmp / "page"
        page.mkdir()
        for name in ("index.html", "shell.html"):
            (page / name).write_text("<!doctype html><title>test app</title>", encoding="utf-8")
        self.env = viewer_service.watched({
            **os.environ, "CAD_RUNTIME_DIR": engine, "CAD_STATE_DIR": str(self.tmp / "state"),
            "CAD_CACHE_DIR": str(self.tmp / "cache"), "CAD_UPDATE_CHECK": "0", "CAD_VIEWER_DIST": str(page),
            "CAD_MCP_APP_DIR": str(page), "CAD_MCP_PRESENTATION": "tabs", "UV_TOOL_DIR": str(self.tmp / "tools"),
            "CI": ""}, self.addCleanup)
        self.work = self.tmp / "work"
        self.work.mkdir()

    def _in(self, value: Any) -> Any:
        """A call's arguments with ``{work}`` this test's folder, as JSON spells it inside a packet (a JSON object's
        text, which a path that starts with ``{work}`` is not)."""
        if isinstance(value, str):
            packet = value.startswith("{") and not value.startswith(WORK)
            return value.replace(WORK, json.dumps(str(self.work))[1:-1] if packet else str(self.work))
        if isinstance(value, list):
            return [self._in(item) for item in value]
        if isinstance(value, dict):
            return {key: self._in(item) for key, item in value.items()}
        return value

    def _out(self, value: Any) -> Any:
        """An answer with this test's folder ``{work}``, and ``/`` between the names of a path under it."""
        if isinstance(value, str):
            for spelled in (str(self.work), self.work.as_posix()):
                if spelled in value:
                    head, _, rest = value.partition(spelled)
                    return head + WORK + rest.replace(os.sep, "/")
            return value
        if isinstance(value, list):
            return [self._out(item) for item in value]
        if isinstance(value, dict):
            return {key: self._out(item) for key, item in value.items()}
        return value

    def _command(self, name: str, arguments: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        """What the tool's command prints with --json for the same arguments, as a person runs it."""
        done = subprocess.run([sys.executable, "-m", "cad._cli", *command_line(name, arguments)], env=self.env,
                              cwd=self.work, stdin=subprocess.DEVNULL, capture_output=True, timeout=300, check=False)
        answer = json.loads(done.stdout)
        return answer.get("ok") is False and "error" in answer, answer

    def test_each_tool_answers_its_exchanges_as_its_command_prints_them(self) -> None:
        files = sorted(DATA.glob("*.json"))
        self.assertEqual(sorted(path.stem for path in files), ["cad_build", "cad_dfm", "cad_export", "cad_inspect", "cad_snapshot"])
        stdio = Stdio(self, self.env)
        stdio.result("initialize", CODEX)
        listed = {tool["name"] for tool in stdio.result("tools/list")["tools"]}
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            for name, text in data.get("files", {}).items():
                (self.work / name).write_text(text, encoding="utf-8", newline="\n")
            for index, exchange in enumerate(data["exchanges"]):
                call = exchange["call"]
                with self.subTest(file=path.name, exchange=index, call=call["name"]):
                    self.assertIn(call["name"], listed)
                    arguments = self._in(call["arguments"])
                    before = set(self.work.iterdir())
                    answered = stdio.tool(call["name"], arguments)
                    error, structured = bool(answered.get("isError")), answered.get("structuredContent")
                    # Each image is the picture the command wrote, in the order its answer names them.
                    images = answered["content"][1:]
                    self.assertEqual(mismatches(exchange.get("images", []), images), [])
                    written = [structured.get("output")] if "output" in (structured or {}) else [
                        picture["output"] for picture in (structured or {}).get("pictures", [])]
                    for image, picture in zip(images, written):
                        self.assertEqual(base64.b64decode(image["data"]), Path(picture).read_bytes())
                    for made in set(self.work.iterdir()) - before:  # the command writes it again, as it did
                        made.unlink()
                    self.assertEqual(error, exchange["isError"], answered)
                    self.assertEqual(json.loads(answered["content"][0]["text"]), structured)
                    self.assertEqual(mismatches(exchange["structuredContent"], self._out(structured)), [])
                    printed = self._command(call["name"], arguments)
                    self.assertEqual(printed[0], error)
                    self.assertEqual(mismatches(exchange["structuredContent"], self._out(printed[1])), [])

    def test_a_packet_longer_than_a_command_line_reaches_its_command_whole(self) -> None:
        # A Quick Edit packet carries each ink mark's points: a few strokes pass what one word of a command line holds
        # on Linux (128 KiB) and what a whole command line holds on Windows (32,767 characters).
        cube = self.work / "cube.stl"
        cube.write_text(json.loads((DATA / "cad_snapshot.json").read_text(encoding="utf-8"))["files"]["cube.stl"],
                        encoding="utf-8", newline="\n")
        count = 12000
        ring = [value for step in range(count) for value in (round(10 + 8 * math.cos(2 * math.pi * step / count), 4),
                                                             round(10 + 8 * math.sin(2 * math.pi * step / count), 4), 20)]
        packet = json.dumps({"input": str(cube), "annotation": {"units": "mm", "parts": {}, "marks": [
            {"kind": "stroke", "points": ring, "color": "#ff0000"}]}, "jobs": [
            {"camera": "top", "outputs": [{"path": str(self.work / "ink.png"), "width": 320, "height": 240}]}]})
        self.assertGreater(len(packet), 200_000)
        stdio = Stdio(self, self.env)
        stdio.result("initialize", CODEX)
        answered = stdio.tool("cad_snapshot", {"job": packet})
        self.assertFalse(answered.get("isError"), answered)
        (picture,) = answered["structuredContent"]["pictures"]
        self.assertEqual(Path(picture["output"]), self.work / "ink.png")
        self.assertEqual(base64.b64decode(answered["content"][1]["data"]), (self.work / "ink.png").read_bytes())


if __name__ == "__main__":
    unittest.main()
