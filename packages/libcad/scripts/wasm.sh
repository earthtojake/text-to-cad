#!/usr/bin/env bash
# libcad's WebAssembly module, dist/libcad.wasm, built with one command as CI builds it (.github/actions/libcad-wasm):
# Emscripten at the release scripts/wasm-key.sh names and OCCT for WebAssembly at its key, each set up once in a cache
# folder outside the checkout, then the core linked (scripts/core.sh) and the module checked (tools/modules.mjs).
# OCCT for the key is taken from that cache; else from the archive a release of this repository carries for it
# (Publish Release attaches one to the release where the key changed), its SHA-256 checked; else, with one line
# saying why, built (scripts/occt.sh: 15 to 30 minutes on four cores) and kept. A warm cache only links. zlib is
# Emscripten's port, else, where its download is refused, a git checkout (zlib(), below).
#
# Usage: wasm.sh [--cache DIR]                  the module
#        wasm.sh fetch [--cache DIR]            OCCT for the key from the cache or a release alone, its folder printed
#        wasm.sh released                       the URL of the archive a release carries for the key (exit 1: none)
#        wasm.sh pack OCCT_DIR OUT_DIR          OCCT_DIR, what scripts/occt.sh installed, archived as a release
#                                               carries it: OUT_DIR/occt-wasm-KEY.tar.gz and its .sha256
# Options: --cache DIR      the cache: by default $XDG_CACHE_HOME/libcad (~/.cache/libcad), ~/Library/Caches/libcad
#                           on macOS; it holds emsdk-VERSION/, occt-wasm-KEY/ and, where OCCT was built, its source
#          --releases URL   the releases to look in, a GitHub API listing (default this repository's)
# GH_TOKEN or GITHUB_TOKEN, where set, is sent to GitHub's API, whose limit for a request with none is 60 an hour.
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
KEY=$("$HERE/scripts/wasm-key.sh")
EMSDK_VERSION=$("$HERE/scripts/wasm-key.sh" --emsdk)
ASSET=occt-wasm-$KEY.tar.gz
RELEASES=https://api.github.com/repos/earthtojake/text-to-cad/releases
case "$(uname -s)" in
  Darwin) CACHE=$HOME/Library/Caches/libcad ;;
  *) CACHE=${XDG_CACHE_HOME:-$HOME/.cache}/libcad ;;
esac

COMMAND=build ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --cache) CACHE=$2; shift 2 ;;
    --releases) RELEASES=$2; shift 2 ;;
    -h|--help) sed -n '2,/^set /p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    -*) echo "wasm.sh: no option $1 (--help)" >&2; exit 2 ;;
    *) ARGS+=("$1"); shift ;;
  esac
done
if [ ${#ARGS[@]} -gt 0 ]; then COMMAND=${ARGS[0]}; ARGS=("${ARGS[@]:1}"); fi

say() { echo "wasm.sh: $*" >&2; }
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }
TEMPS=()
trap 'if [ ${#TEMPS[@]} -gt 0 ]; then rm -rf "${TEMPS[@]}"; fi' EXIT

# released: the archive's URL and its .sha256's, from the first release (newest first) that carries both.
# Exit 1: no release does; exit 2: the releases could not be listed (the reason on stderr).
released() {
  local page=1 listing status auth=()
  # A token goes to GitHub's API alone, never to another listing named by --releases.
  case "$RELEASES" in
    https://api.github.com/*) if [ -n "${GH_TOKEN:-${GITHUB_TOKEN:-}}" ]; then
                                auth=(-H "Authorization: Bearer ${GH_TOKEN:-$GITHUB_TOKEN}"); fi ;;
  esac
  while :; do
    if ! listing=$(curl -fsS ${auth[@]+"${auth[@]}"} -H "Accept: application/vnd.github+json" \
                     "$RELEASES?per_page=100&page=$page" 2>&1); then
      echo "the releases could not be listed (${listing//$'\n'/ })" >&2; return 2
    fi
    status=0
    python3 -I -c '
import json, sys
name = sys.argv[1]
releases = json.load(sys.stdin)
if not releases:
    sys.exit(3)
for release in releases:
    assets = {asset["name"]: asset["browser_download_url"] for asset in release.get("assets", [])}
    if name in assets and name + ".sha256" in assets:
        print(assets[name], assets[name + ".sha256"])
        sys.exit(0)
sys.exit(1)' "$ASSET" <<<"$listing" || status=$?
    case $status in
      0) return 0 ;;
      1) page=$((page + 1)) ;;
      3) echo "no release of this repository carries $ASSET" >&2; return 1 ;;
      *) echo "the releases' listing could not be read" >&2; return 2 ;;
    esac
  done
}

# fetch: OCCT for the key in the cache, from a release where the cache has none; its folder printed. Fails with one
# line saying why, and leaves nothing in the cache.
fetch() {
  local tmp status=0
  [ -d "$CACHE/occt-wasm-$KEY" ] && { echo "$CACHE/occt-wasm-$KEY"; return 0; }
  mkdir -p "$CACHE"
  tmp=$(mktemp -d "$CACHE/.fetch-XXXXXX")
  download "$tmp" || status=$?
  rm -rf "$tmp"
  return $status
}

download() {
  local tmp=$1 urls archive_url sum_url expected found error
  urls=$(released 2>"$tmp/why") || { say "$(cat "$tmp/why")$FALLBACK"; return 1; }
  read -r archive_url sum_url <<<"$urls"
  for url in "$archive_url" "$sum_url"; do
    if ! error=$(curl -fsSL -o "$tmp/${url##*/}" "$url" 2>&1); then
      say "the download of ${url##*/} failed (${error//$'\n'/ })$FALLBACK"; return 1
    fi
  done
  expected=$(cut -d' ' -f1 <"$tmp/$ASSET.sha256")
  found=$(sha256 "$tmp/$ASSET" | cut -d' ' -f1)
  if [ "$found" != "$expected" ]; then
    say "$ASSET's SHA-256 is $found, not the $expected its .sha256 says$FALLBACK"; return 1
  fi
  mkdir "$tmp/x"
  if ! error=$(tar -xzf "$tmp/$ASSET" -C "$tmp/x" 2>&1) || [ ! -f "$tmp/x/occt-wasm-$KEY/lib/libTKernel.a" ] ||
     ! error=$("$HERE/scripts/version.sh" --check "$tmp/x/occt-wasm-$KEY" 2>&1); then
    say "$ASSET holds no OCCT install for the key${error:+ (${error//$'\n'/ })}$FALLBACK"; return 1
  fi
  [ -d "$CACHE/occt-wasm-$KEY" ] || mv "$tmp/x/occt-wasm-$KEY" "$CACHE/occt-wasm-$KEY"
  say "OCCT for WebAssembly from $archive_url"
  echo "$CACHE/occt-wasm-$KEY"
}

# emsdk: Emscripten at its release in the cache, installed and activated where it is not.
emsdk() {
  local dir=$CACHE/emsdk-$EMSDK_VERSION
  mkdir -p "$CACHE"
  if [ "$(cat "$dir/upstream/emscripten/emscripten-version.txt" 2>/dev/null)" != "\"$EMSDK_VERSION\"" ] ||
     [ ! -f "$dir/.emscripten" ]; then
    say "setting up Emscripten $EMSDK_VERSION in $dir (about 1 GB, once)"
    [ -d "$dir/.git" ] || git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$EMSDK_VERSION" \
      https://github.com/emscripten-core/emsdk.git "$dir"
    "$dir/emsdk" install "$EMSDK_VERSION" >&2
    "$dir/emsdk" activate "$EMSDK_VERSION" >&2
  fi
  echo "$dir"
}

# build_occt EMSDK_DIR: OCCT for the key built from its source and kept in the cache; its folder printed.
build_occt() {
  local tag src build install
  tag=$("$HERE/scripts/version.sh" --tag)
  src=$CACHE/occt-src-$tag build=$CACHE/.occt-build-$KEY install=$CACHE/.occt-install-$KEY
  "$HERE/scripts/fetch.sh" occt "$src" >&2
  rm -rf "$build" "$install"
  "$HERE/scripts/occt.sh" "$1" "$src" "$build" "$install" >&2
  rm -rf "$build"
  mv "$install" "$CACHE/occt-wasm-$KEY"
  echo "$CACHE/occt-wasm-$KEY"
}

# zlib: the link takes zlib from Emscripten's port, as CI's does, which Emscripten downloads from GitHub's archive
# once. Where that download is refused (a proxy that lets git through and not the archive) and the port is not in
# Emscripten's cache, zlib is compiled from a git checkout at the port's tag instead (ZLIB_SRC, scripts/core.sh), said
# in one line: the module answers the same, and its bytes are not CI's.
zlib() {
  local tag port url
  [ -z "${ZLIB_SRC:-}" ] || return 0
  tag=$(source "$HERE/scripts/occt-config.sh" && echo "$ZLIB_TAG")
  port=$EMSDK/upstream/emscripten/cache/ports/zlib url=https://github.com/madler/zlib/archive/refs/tags/$tag.tar.gz
  [ -d "$port" ] || curl -fsIL -o /dev/null "$url" 2>/dev/null && return 0
  say "Emscripten's zlib port cannot be downloaded from $url: zlib compiled from a git checkout instead (ZLIB_SRC)"
  "$HERE/scripts/fetch.sh" zlib "$CACHE/zlib-$tag" >&2
  export ZLIB_SRC=$CACHE/zlib-$tag
}

# pack OCCT_DIR OUT_DIR: the install's headers and libraries, OCCT's licence texts and a note of its source, as
# occt-wasm-KEY/ in OUT_DIR/occt-wasm-KEY.tar.gz, beside its .sha256; the archive's path printed.
pack() {
  local occt=$1 out=$2 stage root
  "$HERE/scripts/version.sh" --check "$occt"
  source "$HERE/scripts/occt-config.sh"
  for toolkit in "${OCCT_TOOLKITS[@]}"; do
    [ -f "$occt/lib/lib$toolkit.a" ] || { say "$occt holds no lib/lib$toolkit.a: no OCCT for WebAssembly"; exit 1; }
  done
  stage=$(mktemp -d); TEMPS+=("$stage"); root=$stage/occt-wasm-$KEY
  mkdir -p "$root" "$out"
  cp -R "$occt/include" "$occt/lib" "$root/"
  cp "$HERE/licenses/LICENSE_LGPL_21.txt" "$HERE/licenses/OCCT_LGPL_EXCEPTION.txt" "$root/"
  cat >"$root/SOURCE.txt" <<EOF
OCCT $("$HERE/scripts/version.sh") for WebAssembly: the headers and static libraries libcad's module links, built by
packages/libcad/scripts/occt.sh with Emscripten $EMSDK_VERSION (key $KEY, packages/libcad/scripts/wasm-key.sh).
Source: https://github.com/Open-Cascade-SAS/OCCT at tag $("$HERE/scripts/version.sh" --tag), commit $OCCT_COMMIT, unchanged.
Licence: the GNU LGPL 2.1 (LICENSE_LGPL_21.txt) with the Open CASCADE exception 1.0 (OCCT_LGPL_EXCEPTION.txt).
EOF
  tar -C "$stage" -czf "$out/$ASSET" "occt-wasm-$KEY"
  (cd "$out" && sha256 "$ASSET" >"$ASSET.sha256")
  echo "$out/$ASSET"
}

FALLBACK=""
case "$COMMAND" in
  fetch) fetch ;;
  released)
    why=$(mktemp); TEMPS+=("$why")
    if urls=$(released 2>"$why"); then echo "${urls%% *}"; else status=$?; say "$(cat "$why")"; exit $status; fi ;;
  pack) [ ${#ARGS[@]} -eq 2 ] || { echo "usage: wasm.sh pack OCCT_DIR OUT_DIR" >&2; exit 2; }; pack "${ARGS[@]}" ;;
  build)
    EMSDK=$(emsdk)
    FALLBACK=": building it here (15 to 30 minutes on four cores)"
    OCCT=$(fetch) || OCCT=$(build_occt "$EMSDK")
    zlib
    "$HERE/scripts/core.sh" "$EMSDK" "$OCCT"
    node "$HERE/tools/modules.mjs" "$HERE/dist/libcad.wasm" ;;
  *) echo "wasm.sh: no command $COMMAND (fetch, released, pack; --help)" >&2; exit 2 ;;
esac
