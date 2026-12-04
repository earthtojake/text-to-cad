"""OCCT for WebAssembly is named by one key, packages/libcad/scripts/wasm-key.sh's, wherever it is kept or found:
CI's cache (.github/actions/libcad-wasm), the archive Publish Release attaches to the release where the key changed,
and a checkout's own cache (packages/libcad/scripts/wasm.sh, which builds the module locally). The archive the release
packs is the one the local build fetches, checks and unpacks, and a failure there falls back in one line."""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path

from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

LIBCAD = REPO_ROOT / "packages/libcad"
KEY_SCRIPT = LIBCAD / "scripts/wasm-key.sh"
WASM = LIBCAD / "scripts/wasm.sh"
ACTION = (REPO_ROOT / ".github/actions/libcad-wasm/action.yml").read_text(encoding="utf-8")
PUBLISH = (REPO_ROOT / ".github/workflows/release-publish.yml").read_text(encoding="utf-8")
EMSDK_VERSION = re.search(r"(?m)^EMSDK_VERSION=(\S+)$", KEY_SCRIPT.read_text(encoding="utf-8")).group(1)
# No proxy for the loopback server below.
LOOPBACK_ENV = {name: value for name, value in os.environ.items() if name.lower() not in ("http_proxy", "all_proxy")}


def run(*args: str, cwd: Path = REPO_ROOT, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=120)


def derived(root: Path = LIBCAD) -> str:
    """The key as wasm-key.sh's comment defines it."""
    occt = (root / "VERSION").read_text(encoding="utf-8").strip()
    text = f"emsdk {EMSDK_VERSION}\nocct V{occt.replace('.', '_')}\n"
    for script in ("occt.sh", "occt-config.sh"):
        data = (root / "scripts" / script).read_bytes().replace(b"\r", b"")
        text += f"{script} {hashlib.sha256(data).hexdigest()}\n"
    return hashlib.sha256(text.encode()).hexdigest()[:16]


@unittest.skipIf(sys.platform == "win32", "the build scripts are run in bash on Linux and macOS")
class TheKey(unittest.TestCase):
    def test_the_key_is_its_inputs_hashed_wherever_it_is_asked(self):
        here = run(str(KEY_SCRIPT)).stdout.strip()
        self.assertRegex(here, r"^[0-9a-f]{16}$")
        self.assertEqual(run(str(KEY_SCRIPT), cwd=LIBCAD / "scripts").stdout.strip(), here)
        self.assertEqual(here, derived())
        self.assertEqual(run(str(KEY_SCRIPT), "--emsdk").stdout.strip(), EMSDK_VERSION)

    def test_a_crlf_checkout_has_the_same_key_and_another_occt_script_another(self):
        with temporary_directory(prefix="wasm-key-") as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            shutil.copy(LIBCAD / "VERSION", root / "VERSION")
            for name in ("wasm-key.sh", "version.sh", "occt.sh", "occt-config.sh"):
                shutil.copy(LIBCAD / "scripts" / name, root / "scripts" / name)
            occt = root / "scripts/occt.sh"
            occt.write_bytes(occt.read_bytes().replace(b"\n", b"\r\n"))
            self.assertEqual(run(str(root / "scripts/wasm-key.sh")).stdout.strip(), derived())
            occt.write_bytes(occt.read_bytes() + b"# another flag\n")
            self.assertNotEqual(run(str(root / "scripts/wasm-key.sh")).stdout.strip(), derived())


class OneKeyEverywhere(unittest.TestCase):
    def test_ci_s_cache_is_keyed_by_it_and_builds_with_its_emscripten(self):
        self.assertIn("packages/libcad/scripts/wasm-key.sh)", ACTION)
        self.assertIn("packages/libcad/scripts/wasm-key.sh --emsdk)", ACTION)
        self.assertRegex(ACTION, r"key: libcad-wasm-\$\{\{ steps\.plan\.outputs\.key \}\}\n")
        self.assertNotIn("hashFiles", ACTION)
        self.assertNotIn(EMSDK_VERSION, ACTION)

    def test_the_release_attaches_the_archive_where_no_release_carries_its_key(self):
        self.assertIn("packages/libcad/scripts/wasm.sh released", PUBLISH)
        self.assertIn('packages/libcad/scripts/wasm.sh pack "$RUNNER_TEMP/occt-wasm"', PUBLISH)
        self.assertIn('"$RUNNER_TEMP"/occt-archive/*', PUBLISH)

    def test_the_local_build_names_its_cache_and_the_archive_by_it(self):
        script = WASM.read_text(encoding="utf-8")
        self.assertIn('KEY=$("$HERE/scripts/wasm-key.sh")', script)
        self.assertIn('EMSDK_VERSION=$("$HERE/scripts/wasm-key.sh" --emsdk)', script)
        self.assertIn("ASSET=occt-wasm-$KEY.tar.gz", script)
        self.assertNotIn(EMSDK_VERSION, script)


class Releases(http.server.SimpleHTTPRequestHandler):
    """A releases listing as GitHub's API pages it, over the files of one folder."""

    listing: list[dict] = []

    def do_GET(self):
        if self.path.startswith("/releases?"):
            page = int(re.search(r"[?&]page=(\d+)", self.path).group(1))
            body = json.dumps(self.listing if page == 1 else []).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, *args):
        pass


@unittest.skipIf(sys.platform == "win32", "the build scripts are run in bash on Linux and macOS")
@unittest.skipUnless(shutil.which("curl") and shutil.which("tar"), "curl and tar")
class TheArchive(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(temporary_directory(prefix="occt-wasm-")))
        self.key = run(str(KEY_SCRIPT)).stdout.strip()
        self.asset = f"occt-wasm-{self.key}.tar.gz"
        install = self.tmp / "install"
        (install / "include/opencascade").mkdir(parents=True)
        occt = (LIBCAD / "VERSION").read_text(encoding="utf-8").strip()
        (install / "include/opencascade/Standard_Version.hxx").write_text(f'#define OCC_VERSION_COMPLETE "{occt}"\n', encoding="utf-8")
        (install / "lib").mkdir()
        config = (LIBCAD / "scripts/occt-config.sh").read_text(encoding="utf-8")
        for toolkit in re.search(r"OCCT_TOOLKITS=\(([^)]*)\)", config).group(1).split():
            (install / "lib" / f"lib{toolkit}.a").write_bytes(toolkit.encode())
        packed = run(str(WASM), "pack", str(install), str(self.tmp / "served"))
        self.assertEqual(packed.returncode, 0, packed.stderr)
        self.assertEqual(packed.stdout.strip(), str(self.tmp / "served" / self.asset))
        handler = lambda *args: Releases(*args, directory=str(self.tmp / "served"))  # noqa: E731
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def list_releases(self, *names: str) -> None:
        Releases.listing = [{"tag_name": "v0.2.0", "assets": [{"name": "cad.whl", "browser_download_url": "x"}]},
                            {"tag_name": "v0.1.0", "assets": [{"name": name, "browser_download_url": f"{self.base}/{name}"}
                                                              for name in names]}]

    def fetch(self) -> subprocess.CompletedProcess[str]:
        return run(str(WASM), "fetch", "--cache", str(self.tmp / "cache"), "--releases", f"{self.base}/releases",
                   env=LOOPBACK_ENV)

    def test_the_archive_a_release_carries_is_checked_and_unpacked_into_the_cache(self):
        self.list_releases(self.asset, f"{self.asset}.sha256")
        found = run(str(WASM), "released", "--releases", f"{self.base}/releases", env=LOOPBACK_ENV)
        self.assertEqual(found.stdout.strip(), f"{self.base}/{self.asset}", found.stderr)
        fetched = self.fetch()
        self.assertEqual(fetched.returncode, 0, fetched.stderr)
        occt = Path(fetched.stdout.strip())
        self.assertEqual(occt, self.tmp / "cache" / f"occt-wasm-{self.key}")
        self.assertEqual((occt / "lib/libTKernel.a").read_bytes(), b"TKernel")
        for name in ("LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt"):
            self.assertEqual((occt / name).read_bytes(), (LIBCAD / "licenses" / name).read_bytes())
        source = (occt / "SOURCE.txt").read_text(encoding="utf-8")
        commit = re.search(r"OCCT_COMMIT=(\w+)", (LIBCAD / "scripts/occt-config.sh").read_text(encoding="utf-8")).group(1)
        self.assertIn(commit, source)
        self.assertIn(self.key, source)
        # Warm: the cache answers, and nothing is asked of the releases.
        Releases.listing = []
        self.assertEqual(self.fetch().stdout.strip(), str(occt))

    def test_an_archive_that_is_not_its_sha256_s_is_refused_in_one_line(self):
        self.list_releases(self.asset, f"{self.asset}.sha256")
        with open(self.tmp / "served" / self.asset, "ab") as archive:
            archive.write(b"\0")
        fetched = self.fetch()
        self.assertEqual(fetched.returncode, 1)
        self.assertRegex(fetched.stderr, rf"^wasm\.sh: {re.escape(self.asset)}'s SHA-256 is [0-9a-f]{{64}}, not the [0-9a-f]{{64}} its \.sha256 says\n$")
        self.assertEqual(list((self.tmp / "cache").iterdir()), [])

    def test_no_release_carrying_the_key_is_said_in_one_line(self):
        self.list_releases(f"occt-wasm-{'0' * 16}.tar.gz", f"occt-wasm-{'0' * 16}.tar.gz.sha256")
        fetched = self.fetch()
        self.assertEqual(fetched.returncode, 1)
        self.assertEqual(fetched.stderr, f"wasm.sh: no release of this repository carries {self.asset}\n")
        self.assertEqual(list((self.tmp / "cache").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
