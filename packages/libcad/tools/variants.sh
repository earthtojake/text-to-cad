#!/usr/bin/env bash
# Build the profiling core and each cheaper variant (src/base/profile.hpp), natively, for tools/profile.py.
# Usage: variants.sh OCCT_INCLUDE_DIR OCCT_LIB_DIR OUT_DIR [NAME...]
# NAMEs (default all): profile (the default rules), v1 (the facts' first rules), nocheck nofacebox plainbox optimalbox
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
declare -A SWITCHES=(
  [profile]=""
  [v1]="-DCAD_FACTS_V1"
  [nocheck]="-DCAD_NO_CHECK"
  [nofacebox]="-DCAD_NO_FACE_BOX"
  [plainbox]="-DCAD_PLAIN_BOX"
  [optimalbox]="-DCAD_OPTIMAL_BOX"
)
ORDER=(profile v1 nocheck nofacebox plainbox optimalbox)
INC=$1 LIB=$2 OUT=$3; shift 3
for name in "${@:-${ORDER[@]}}"; do
  # shellcheck disable=SC2086
  "$HERE/tools/native.sh" "$INC" "$LIB" "$OUT/libcad-$name.so" -DCAD_PROFILE ${SWITCHES[$name]} &
done
wait
