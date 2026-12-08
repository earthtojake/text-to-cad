#!/usr/bin/env bash
# Exercise the shipped launch command, its authenticated page at /p/<id> and the page drawing a STEP the viewer serves,
# of the structure and meshes the viewer makes of it.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

HOST="127.0.0.1"
# VIEWER_RUNTIME_DIR points the smoke test at a client bundled somewhere else
# (CAD_RUNTIME_CHECK_DIR-style scratch builds). CI uses the default.
RUNTIME="${VIEWER_RUNTIME_DIR:-$REPO_ROOT/packages/cad/src/cad/_static/viewer}"

echo "==> viewer launch smoke test (\$PYTHON -m cad._viewer)"

# The built client has to be IN the wheel's runtime: its absence is the exact regression
# this guards, and it surfaces as a served page that is 404 rather than as a bad server.
if [ ! -f "$RUNTIME/index.html" ]; then
  echo "FAIL: no bundled viewer client at $RUNTIME (index.html missing)" >&2
  echo "      Run scripts/bundle/bundle.sh first (test.yml bundles before this step)." >&2
  exit 1
fi
export CAD_VIEWER_DIST="$RUNTIME"

pick_interpreter() {
  local candidates=()
  if [ -n "${VIEWER_PYTHON:-}" ]; then
    candidates=("$VIEWER_PYTHON")
  else
    candidates=(
      "$REPO_ROOT/.venv/bin/python"
      "$REPO_ROOT/.venv/Scripts/python.exe"
      python3
      python
    )
  fi

  local candidate resolved
  FOUND_INTERPRETER=""
  for candidate in "${candidates[@]}"; do
    resolved="$(command -v "$candidate" 2>/dev/null || true)"
    [ -n "$resolved" ] && [ -x "$resolved" ] || continue
    [ -n "$FOUND_INTERPRETER" ] || FOUND_INTERPRETER="$resolved"
    if "$resolved" -c 'import importlib.util, sys; sys.exit(0 if importlib.util.find_spec("cad._viewer") else 1)' \
        >/dev/null 2>&1; then
      PYTHON="$resolved"
      return 0
    fi
  done
  return 1
}

if ! pick_interpreter; then
  if [ -n "${VIEWER_PYTHON:-}" ]; then
    echo "FAIL: VIEWER_PYTHON=$VIEWER_PYTHON cannot run, or cannot import the viewer (cad._viewer)." >&2
  elif [ -z "$FOUND_INTERPRETER" ]; then
    echo "FAIL: no Python interpreter found (tried the repo venv, python3, and python)." >&2
    echo "      Run uv sync, or set VIEWER_PYTHON to an interpreter that imports cad._viewer." >&2
    exit 1
  else
    echo "FAIL: the viewer (cad._viewer) is not importable from $FOUND_INTERPRETER." >&2
  fi
  echo "      This test imports a real STEP end to end, so the launching interpreter" >&2
  echo "      needs the packages: uv sync, or set VIEWER_PYTHON." >&2
  exit 1
fi
export VIEWER_RUNTIME_DIR="$RUNTIME"
"$PYTHON" - <<'PYTHON'
import json, os, subprocess, sys, tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory(prefix="cv-") as temporary:
    root = Path(temporary)
    env = {**os.environ, "CAD_RUNTIME_DIR": str(root / "engine"),
           "CAD_STATE_DIR": str(root / "state"),
           "CAD_CACHE_DIR": str(root / "no-0.7-store"), "CAD_VIEWER_PORT": "0",
           "CAD_ENGINE_STANDBY": "0"}
    def launch(*options):
        result = subprocess.run([sys.executable, "-m", "cad._viewer", "--json", *options],
                                cwd=root, env=env, capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stderr or result.stdout
        return json.loads(result.stdout)
    try:
        # A launch starts no server: this checkout's is started first, as a person or an agent starts one
        # (`cad server start`), in this test's own folders, and stopped on the way out.
        started = subprocess.run([sys.executable, "-m", "cad._cli", "server", "start"], cwd=root, env=env,
                                 capture_output=True, text=True, timeout=180)
        assert started.returncode == 0, started.stderr or started.stdout
        first = launch()
        again = launch()
        assert first["pid"] == again["pid"] and first["port"] == again["port"]
        with urlopen(Request(first["apiUrl"]+"/api/server", headers={"Authorization": "Bearer "+first["token"]})) as response:
            served = json.load(response)
        # The engine at the launch's address answers the link that launch printed, and says which start of it it
        # is. It says no folder of this computer; the launch's own reply says the one it ran in, as its start.
        assert served["instance"], served
        assert os.path.realpath(first["start"]) == os.path.realpath(root), first
        # The STEP the page imports: one cylinder, written by build123d's own STEP export, so that no
        # CAD file is committed.
        import build123d as bd
        part = bd.Pos(42, 0, 2) * bd.Cylinder(3, 14)
        part.label = "smoke"
        fixture = root / "smoke.step"
        bd.export_step(part, str(fixture))
        # A launch given a file registers it and lands on its page, /p/<id>.
        opened = launch(str(fixture))
        assert opened["pid"] == first["pid"]
        page_path = urlsplit(opened["url"]).path
        assert page_path == "/p/" + opened["documents"][0]["id"], opened
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 1000, "height": 720})
                errors, asked = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("response", lambda response: asked.append((urlsplit(response.url), response.status)))
                # The page draws the STEP of what the viewer makes of it: its structure and its parts' meshes, read
                # from /api/derived (made by the file's reader where the store lacks them). It reads neither the
                # file's bytes nor any WebAssembly module: the page derives nothing of a document the viewer serves.
                document = opened["documents"][0]["id"]
                page.goto(opened["url"])
                page.locator(".cad-loading-overlay").wait_for(state="hidden", timeout=120000)
                page.wait_for_function("() => { const b = window.__cadStage?.()?.bounds; "
                                       "return b && b.min.some((v, a) => b.max[a] - v > 0); }", timeout=120000)
                assert page.locator("canvas").first.is_visible()
                assert not errors, errors
                kinds = {(parse_qs(url.query).get("kind") or [""])[0] for url, status in asked
                         if url.path == "/api/derived" and status == 200
                         and parse_qs(url.query).get("doc") == [document]}
                assert {"structure", "mesh"} <= kinds, (kinds, [url.geturl() for url, _status in asked])
                read = [url.path for url, _status in asked
                        if url.path == f"/api/documents/{document}/file" or url.path.endswith(".wasm")]
                assert not read, read
                # The address keeps a working link, so the same page opens in another browser on this machine.
                assert "token=" in page.url, page.url
                assert urlsplit(page.url).path == page_path, page.url
                print("Bundled viewer drew a STEP on the engine at /p/<id> of the structure and meshes the viewer made of it, reading neither its file nor any WebAssembly module; launch reuse and authentication passed.")
            finally:
                browser.close()
    finally:
        subprocess.run([sys.executable, "-m", "cad._cli.engine_verbs", "stop"], env=env, capture_output=True, timeout=120)
PYTHON
