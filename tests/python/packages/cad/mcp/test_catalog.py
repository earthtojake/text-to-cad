"""The verb tools are their commands: the catalogue (``cad._mcp.catalog``) is read off each command's parser, every
argument it gives a tool is an option or a positional that parser reads, and every option it reads is an argument;
``cad mcp`` lists the tools as the catalogue gives them, and the hosted service's MCP server takes the ones it offers
(``as_json``); what each tool answers is held by its exchanges (``stdio/test_verbs.py``)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from cad._mcp import catalog
from cad._mcp.catalog import Refused, command_line
from cad._mcp.protocol import RequestContext
from cad._mcp.server import _REMOVED_TOOLS
from cad._mcp.stdio.transport import initialize_params
from tests.python.support.mcp_session import session
CODEX = {"protocolVersion": "2025-06-18", "capabilities": {},
         "clientInfo": {"name": "codex-mcp-client", "version": "0.159.0"}}
# A value of each kind, as a call gives it; a path where an argument names a file.
_PATHS = {"source": "/models/part.xbf", "dst": "/models/out.step"}


def sample(name: str, schema: dict[str, Any]) -> Any:
    """A value ``schema`` takes."""
    if schema["type"] == "array":
        count = schema.get("minItems", 1)
        return [sample(name, schema["items"]) for _ in range(max(count, 1))]
    if "enum" in schema:
        return schema["enum"][-1]
    return {"boolean": True, "integer": 3, "number": 0.5}.get(schema["type"], _PATHS.get(name, f"{name}-value"))


def parsed(action: argparse.Action, value: Any) -> Any:
    """What the command's parser holds of an argument the tool was given ``value``."""
    convert = action.type if callable(action.type) else str
    if action.nargs == 0:
        return value
    if isinstance(value, list):
        return [parsed(action, item) if isinstance(item, list) else convert(str(item)) for item in value]
    return convert(value if isinstance(value, str) else str(value))


class TheCatalogueIsTheCommands(unittest.TestCase):
    def test_the_hosted_server_takes_the_tools_it_offers_and_none_the_local_server_offers_alone(self) -> None:
        taken = json.loads(catalog.as_json())["tools"]
        self.assertEqual([entry["name"] for entry in taken],
                         [entry["name"] for entry in catalog.catalog() if entry["command"] not in catalog.LOCAL_ONLY])
        self.assertEqual(taken, [entry for entry in catalog.catalog() if "hosted" in entry["servers"]])
        self.assertTrue(taken)

    def test_every_argument_is_what_its_command_reads_and_every_option_an_argument(self) -> None:
        for entry in catalog.catalog():
            verb = entry["command"]
            with self.subTest(tool=entry["name"]):
                self.assertEqual(entry["name"], f"cad_{verb}")
                parser = catalog._parser(verb)  # noqa: SLF001 - the command's own parser
                flags = {flag: action for action in parser._actions for flag in action.option_strings}  # noqa: SLF001
                # Of options that exclude each other (``cad build``'s --locked and --frozen), a call gives the first.
                excluded = {max(action.option_strings, key=len) for group in parser._mutually_exclusive_groups  # noqa: SLF001
                            for action in group._group_actions[1:]}  # noqa: SLF001
                options = {max(action.option_strings, key=len) for action in parser._actions  # noqa: SLF001
                           if action.option_strings and not {"-h", "--json"} & set(action.option_strings)}
                self.assertEqual({argument["flag"] for argument in entry["arguments"] if "flag" in argument}, options)
                positionals = [action for action in parser._actions if not action.option_strings]  # noqa: SLF001
                for server in entry["servers"]:
                    offered = [argument for argument in entry["arguments"] if server in argument["servers"]
                               and argument.get("flag") not in excluded]
                    places = sorted(argument["position"] for argument in offered if "position" in argument)
                    self.assertEqual(places, list(range(len(places))), server)
                    # The first is what the command is of: a file, the home's place (``cad list``), or a document's
                    # link (``cad clone``).
                    self.assertEqual(offered[0]["name"], {"list": "place", "clone": "link"}.get(verb, "source"))
                    # Every argument at once, on the command line the tool runs, read by the command's own parser.
                    arguments = {argument["name"]: sample(argument["name"], argument["schema"]) for argument in offered}
                    words = command_line(entry["name"], arguments, server)
                    self.assertEqual((words[0], words[-1]), (verb, "--json"))
                    taken = {argument["position"] for argument in offered if "position" in argument}
                    for place, action in enumerate(positionals):  # what the server gives itself (hosted, the DST)
                        if place not in taken and action.required:
                            words.insert(1 + place, f"/given/{action.dest}")
                    read = parser.parse_args(words[1:])
                    for argument in offered:
                        action = positionals[argument["position"]] if "position" in argument else flags[argument["flag"]]
                        held = getattr(read, action.dest)
                        given = arguments[argument["name"]]
                        if action.nargs == argparse.ONE_OR_MORE:
                            held = held[0]
                        self.assertEqual(held, parsed(action, given), f"{server} {argument['name']}")

    def test_a_call_the_tool_does_not_take_is_refused_in_words(self) -> None:
        for arguments, said in (
                ({}, "cad_inspect: missing source. cad_inspect takes source, optionally ref, query"),
                ({"source": "/a.xbf", "colour": "red"}, "cad_inspect: unknown colour."),
                ({"source": "/a.xbf", "query": "everything"}, "query is one of summary, structure, closure"),
                ({"source": "/a.xbf", "interference": "yes"}, "interference is a boolean, not \"yes\""),
                ({"source": "/a.xbf", "fit": [["a"]]}, "fit is an array of 2"),
                ({"source": "-x.xbf"}, "source starts with a dash")):
            with self.subTest(arguments=arguments), self.assertRaises(Refused) as refused:
                command_line("cad_inspect", arguments)
            self.assertIn(said, str(refused.exception))
        # A null is an argument not given; a value is its own word, never read as an option.
        self.assertEqual(command_line("cad_inspect", {"source": "/a.xbf", "ref": None, "pose": ["-x"]}),
                         ["inspect", "/a.xbf", "--pose=-x", "--json"])

    def test_each_server_offers_what_it_can_mean(self) -> None:
        local = {tool["name"]: tool for tool in catalog.listed("local")}
        hosted = {tool["name"]: tool for tool in catalog.listed("hosted")}
        self.assertEqual(list(local), ["cad_build", "cad_inspect", "cad_snapshot", "cad_export", "cad_dfm", "cad_list",
                                       "cad_delete", "cad_push", "cad_clone"])
        # cad_build builds a script of the computer's, cad_list reads its viewer's home and cad_delete forgets a file
        # of it; cad_push sends a file of the computer's to the account and cad_clone writes a document's files into a
        # folder of it: the hosted service's tools of those names are its own, no command's.
        self.assertEqual(catalog.LOCAL_ONLY, {"build", "list", "delete", "push", "clone"})
        self.assertEqual(list(hosted), ["cad_inspect", "cad_snapshot", "cad_export", "cad_dfm"])
        self.assertEqual(local["cad_build"]["inputSchema"]["required"], ["source"])
        self.assertFalse(local["cad_build"]["annotations"]["readOnlyHint"])
        # Locally a tool writes a file of the computer's; hosted, nothing of the computer's is named.
        self.assertEqual(local["cad_export"]["inputSchema"]["required"], ["source", "dst"])
        self.assertEqual(hosted["cad_export"]["inputSchema"]["required"], ["source", "format"])
        self.assertEqual(hosted["cad_export"]["inputSchema"]["properties"]["format"]["enum"],
                         ["step", "glb", "stl", "3mf", "dxf", "xbf"])
        for name, tool in hosted.items():
            properties = set(tool["inputSchema"]["properties"])
            self.assertFalse(properties & {"dst", "out", "as", "packages", "urdf", "printer"}, name)
            self.assertTrue(tool["annotations"]["readOnlyHint"], name)
        self.assertFalse(local["cad_export"]["annotations"]["readOnlyHint"])
        self.assertTrue(local["cad_inspect"]["annotations"]["readOnlyHint"])

    def test_a_local_tool_runs_on_the_remote_where_its_call_asks_and_says_it_may(self) -> None:
        """A verb given a document's link runs on the remote, and a build with ``remote`` builds there: the same
        tools, their command's own words, each saying that it may reach past this computer; hosted, a tool reads the
        account's files and reaches nowhere else."""
        local = {tool["name"]: tool for tool in catalog.listed("local")}
        hosted = {tool["name"]: tool for tool in catalog.listed("hosted")}
        build = local["cad_build"]["inputSchema"]["properties"]
        self.assertEqual((build["remote"]["type"], build["name"]["type"], build["out"]["type"]),
                         ("boolean", "string", "string"))
        self.assertEqual(command_line("cad_build", {"source": "/models/arm.py::arm", "remote": True,
                                                    "name": "parts/arm.py", "out": "parts/left.xbf"}),
                         ["build", "/models/arm.py::arm", "--remote", "--name=parts/arm.py", "--out=parts/left.xbf",
                          "--json"])
        self.assertIn("With remote true the script is built on cad.fun", local["cad_build"]["description"])
        link = "https://cad.fun/p/0a1b2c3d-0000-4000-8000-00000000000a"
        self.assertEqual(command_line("cad_export", {"source": link, "dst": "/models/arm.step"}),
                         ["export", link, "/models/arm.step", "--json"])
        for name in ("cad_build", "cad_inspect", "cad_snapshot", "cad_export", "cad_dfm"):
            self.assertTrue(local[name]["annotations"]["openWorldHint"], name)
            if name in hosted:
                self.assertFalse(hosted[name]["annotations"]["openWorldHint"], name)
                self.assertIn("a document's link (https://cad.fun/p/<id>)",
                              local[name]["inputSchema"]["properties"]["source"]["description"])

    def test_cad_list_reads_the_home_or_the_account_and_cad_delete_deletes_a_file_or_a_link_asked_first(self) -> None:
        local = {tool["name"]: tool for tool in catalog.listed("local")}
        self.assertEqual(local["cad_list"]["inputSchema"]["properties"].keys(), {"place", "remote", "search"})
        self.assertNotIn("required", local["cad_list"]["inputSchema"], "the place is Recents where none is named")
        self.assertEqual(local["cad_list"]["inputSchema"]["properties"]["place"]["default"], "recents")
        self.assertEqual(local["cad_list"]["inputSchema"]["properties"]["remote"]["type"], "boolean")
        # A read; with remote, of the account's home on the remote, which is not this computer's.
        self.assertEqual(local["cad_list"]["annotations"], {"readOnlyHint": True, "destructiveHint": False,
                                                            "idempotentHint": True, "openWorldHint": True})
        self.assertEqual(command_line("cad_list", {}), ["list", "--json"])
        self.assertEqual(command_line("cad_list", {"place": "starred", "search": "arm x"}),
                         ["list", "starred", "--search=arm x", "--json"])
        self.assertEqual(command_line("cad_list", {"remote": True}), ["list", "--remote", "--json"])
        # Of a path it removes the file from the disk, and of a link it deletes the account's document; neither can
        # be undone, the tool says so first, and yes is the person's consent to either.
        self.assertEqual(local["cad_delete"]["inputSchema"]["properties"].keys(), {"source", "yes"})
        self.assertEqual(local["cad_delete"]["inputSchema"]["required"], ["source"])
        self.assertEqual(local["cad_delete"]["annotations"], {"readOnlyHint": False, "destructiveHint": True,
                                                              "idempotentHint": True, "openWorldHint": True})
        self.assertEqual(command_line("cad_delete", {"source": "/models/arm.stl"}), ["delete", "/models/arm.stl", "--json"])
        link = "https://cad.fun/p/0a1b2c3d-0000-4000-8000-00000000000a"
        self.assertEqual(command_line("cad_delete", {"source": link, "yes": True}), ["delete", link, "--yes", "--json"])
        self.assertEqual(command_line("cad_delete", {"source": "/models/arm.stl", "yes": True}),
                         ["delete", "/models/arm.stl", "--yes", "--json"])
        said = local["cad_delete"]["description"]
        self.assertTrue(said.startswith("Delete a file from this computer's disk"), said)
        for words in ("not moved to the trash", "it cannot be undone", "its .xbf alone, its script stays",
                      "Recents and Starred", "what the cache kept of it", "confirmation_required",
                      "names the exact path that would be removed", "pass yes true only once they have agreed",
                      "a project's own folder is never deleted"):
            self.assertIn(words, said)

    def test_cad_push_sends_a_file_to_the_account_and_cad_clone_writes_a_documents_files(self) -> None:
        local = {tool["name"]: tool for tool in catalog.listed("local")}
        push, clone = local["cad_push"], local["cad_clone"]
        self.assertEqual((list(push["inputSchema"]["properties"]), push["inputSchema"]["required"]),
                         (["source", "name", "share", "no_source", "yes"], ["source"]))
        self.assertEqual({name: schema["type"] for name, schema in push["inputSchema"]["properties"].items()},
                         {"source": "string", "name": "string", "share": "boolean", "no_source": "boolean",
                          "yes": "boolean"})
        # It changes what anyone with a shared document's link sees, on a computer that is not this one.
        self.assertEqual(push["annotations"], {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True,
                                               "openWorldHint": True})
        self.assertEqual(command_line("cad_push", {"source": "/models/arm.xbf"}), ["push", "/models/arm.xbf", "--json"])
        self.assertEqual(command_line("cad_push", {"source": "/models/arm.xbf", "name": "arm/arm.xbf", "share": True,
                                                   "no_source": True, "yes": True}),
                         ["push", "/models/arm.xbf", "--name=arm/arm.xbf", "--share", "--no-source", "--yes", "--json"])
        for words in ("signed-in cad.fun account", "confirmation_required", "yes true says they agreed", "cad login"):
            self.assertIn(words, push["description"])
        # A clone writes a new folder of the computer's, which a call names: a tool has no folder it runs in.
        self.assertEqual((list(clone["inputSchema"]["properties"]), clone["inputSchema"]["required"]),
                         (["link", "dst"], ["link", "dst"]))
        self.assertEqual(clone["annotations"], {"readOnlyHint": False, "destructiveHint": False,
                                                "idempotentHint": False, "openWorldHint": True})
        link = "https://cad.fun/p/0a1b2c3d-0000-4000-8000-00000000000a"
        self.assertEqual(command_line("cad_clone", {"link": link, "dst": "/models/arm"}),
                         ["clone", link, "/models/arm", "--json"])
        with self.assertRaises(Refused) as refused:
            command_line("cad_clone", {"link": link})
        self.assertIn("missing dst", str(refused.exception))
        for words in ("It runs nothing and builds nothing", "the source is its author's code"):
            self.assertIn(words, clone["description"])

    def test_a_tool_that_needs_a_sign_in_says_how_one_is_made_with_or_without_a_cad_command(self) -> None:
        # The CAD app runs from uvx, where no `cad` command need be installed: a sign-in is the person's, made in a
        # terminal, by the installed command or by uvx's, and kept for every cad of theirs.
        tools = {tool["name"]: tool for tool in catalog.listed("local")}
        for name in ("cad_build", "cad_list", "cad_push"):
            with self.subTest(tool=name):
                said = tools[name]["description"]
                self.assertIn("which the person makes in a terminal: `cad login`, or `uvx cad login` where no cad "
                              "command is installed", said)
                self.assertNotIn("which a person runs", said)

    def test_a_tool_says_what_a_call_does_where_its_commands_help_does_not(self) -> None:
        # A call has no standard input, so no tool offers -; a job's picture that names no path goes into out locally,
        # and hosted, where there is no out, each is answered as an image.
        for server, folder in (("local", "naming none, in out;"), ("hosted", "each output answered as an image;")):
            with self.subTest(server=server):
                tools = catalog.listed(server)
                said = [schema.get("description", "") for tool in tools
                        for schema in tool["inputSchema"]["properties"].values()]
                self.assertFalse([words for words in said if "standard input" in words])
                snapshot = {tool["name"]: tool for tool in tools}["cad_snapshot"]["inputSchema"]["properties"]
                for name in ("job", "annotation"):
                    self.assertIn("its JSON or a file of it", snapshot[name]["description"])
                self.assertIn(folder, snapshot["job"]["description"])
                self.assertNotIn("--out", snapshot["job"]["description"])

    def test_cad_snapshot_alone_answers_its_pictures_as_images(self) -> None:
        # On either server: an agent that cannot open a file of the computer that drew the picture still sees it.
        images = {entry["name"]: entry["images"] for entry in catalog.catalog()}
        self.assertEqual(images, {"cad_build": None, "cad_inspect": None, "cad_snapshot": catalog.IMAGES,
                                  "cad_export": None, "cad_dfm": None, "cad_list": None, "cad_delete": None,
                                  "cad_push": None, "cad_clone": None})
        self.assertEqual(catalog.IMAGES, {"mimeType": "image/png", "maxCount": 8, "maxBytes": 3 * 2**20})
        for server in catalog.SERVERS:
            described = {tool["name"]: tool["description"] for tool in catalog.listed(server)}
            self.assertIn("each picture it drew as an image (PNG; at most 8, each at most 3 MiB", described["cad_snapshot"])
            self.assertNotIn("as an image", described["cad_inspect"])


class APicturesBound(unittest.TestCase):
    def test_each_picture_within_the_bound_is_an_image_and_any_other_is_named(self) -> None:
        import base64

        from cad._mcp.server import pictures

        png = b"\x89PNG\r\n\x1a\n" + b"\0" * 8
        with tempfile.TemporaryDirectory() as folder:
            for name, data in (("a.png", png), ("b.png", png + b"\0" * 16), ("c.png", b"not a picture"),
                               ("d.png", png), ("e.png", png)):
                (Path(folder) / name).write_bytes(data)
            bound = {"mimeType": "image/png", "maxCount": 2, "maxBytes": len(png)}
            # One picture, by the path its command named, relative to where it ran.
            self.assertEqual(pictures({"ok": True, "output": "a.png"}, folder, bound),
                             [{"type": "image", "data": base64.b64encode(png).decode("ascii"), "mimeType": "image/png"}])
            # A job's: too large, no PNG, gone, past the count -- each named in the text after the images.
            answer = {"ok": True, "pictures": [{"output": str(Path(folder) / name)}
                                               for name in ("a.png", "b.png", "c.png", "gone.png", "d.png", "e.png")]}
            found = pictures(answer, None, bound)
            self.assertEqual([item["type"] for item in found], ["image", "image", "text"])
            self.assertEqual(base64.b64decode(found[1]["data"]), png)
            said = found[-1]["text"]
            for name, why in (("b.png", f"over {len(png)} bytes"), ("c.png", "no PNG"), ("gone.png", "not there"),
                              ("e.png", "past 2 pictures")):
                self.assertIn(f"{Path(folder) / name} ({why})", said)
            self.assertNotIn("a.png", said)


class CadMcpListsTheCatalogue(unittest.TestCase):
    def test_the_codex_app_is_listed_the_verb_tools_as_the_catalogue_gives_them(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            server = session(Path(folder) / "state")
            server.handle("initialize", initialize_params(CODEX), None)
            tools = server.handle("tools/list", {}, None)["tools"]
        verbs = [tool for tool in tools if tool["name"] in {"cad_build", "cad_inspect", "cad_snapshot", "cad_export",
                                                            "cad_dfm", "cad_list", "cad_delete", "cad_push",
                                                            "cad_clone"}]
        self.assertEqual(verbs, catalog.listed("local"))
        # The tools 0.11.10 removed are back, and answer as tools; the two 0.12 removed are still removed.
        self.assertEqual(sorted(_REMOVED_TOOLS), ["cad_screenshot", "cad_view"])
        self.assertFalse({"cad_view", "cad_screenshot"} & {tool["name"] for tool in tools})

    def test_a_commands_refusal_is_counted_by_the_reason_the_command_named(self) -> None:
        from cad._cli.errors import REASONS
        from cad._mcp.server import _VERB_FAILURES
        from cad._telemetry.recorder import FAILURES

        self.assertLessEqual(set(_VERB_FAILURES), set(REASONS))
        self.assertLessEqual(set(_VERB_FAILURES.values()), FAILURES)

    def test_a_relative_source_or_dst_is_refused_before_anything_runs(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            server = session(Path(folder) / "state")
            server.handle("initialize", initialize_params(CODEX), None)
            context = RequestContext(1, {"threadId": "t"})
            for arguments in ({"source": "part.stl", "dst": "/out.glb"}, {"source": "/part.stl", "dst": "out.glb"}):
                with self.subTest(arguments=arguments):
                    answered = server.handle("tools/call", {"name": "cad_export", "arguments": arguments}, context)
                    self.assertTrue(answered["isError"])
                    self.assertIn("is not an absolute path", answered["content"][0]["text"])
                    self.assertNotIn("structuredContent", answered)

    def test_standard_input_for_a_job_or_an_annotation_is_refused_before_anything_runs(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            server = session(Path(folder) / "state")
            server.handle("initialize", initialize_params(CODEX), None)
            for key in ("job", "annotation"):
                with self.subTest(key=key), mock.patch("cad._mcp.server._spawned") as spawned:
                    answered = server.handle("tools/call", {"name": "cad_snapshot", "arguments": {
                        "source": str(Path(folder) / "part.stl"), key: "-"}}, RequestContext(1, {"threadId": "t"}))
                    self.assertTrue(answered["isError"])
                    self.assertEqual(answered["content"][0]["text"], f"cad_snapshot: {key} is -: give the JSON itself "
                                                                     "or a file of it: a tool call has no standard input.")
                    spawned.assert_not_called()

    def test_a_command_whose_process_cannot_be_started_is_an_error_that_says_why(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            server = session(Path(folder) / "state")
            server.handle("initialize", initialize_params(CODEX), None)
            missing = str(Path(folder) / "gone" / "python")
            arguments = {"source": str(Path(folder) / "part.stl"), "dst": str(Path(folder) / "part.glb")}
            with mock.patch.object(sys, "executable", missing):
                answered = server.handle("tools/call", {"name": "cad_export", "arguments": arguments},
                                         RequestContext(1, {"threadId": "t"}))
        self.assertTrue(answered["isError"])
        said = answered["content"][0]["text"]
        self.assertTrue(said.startswith(f"cad export could not be started: {missing}: "), said)
        self.assertGreater(len(said), len(f"cad export could not be started: {missing}: "))


if __name__ == "__main__":
    unittest.main()
