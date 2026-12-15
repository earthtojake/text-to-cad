#!/bin/sh
# A prompt, a part made with cad, and quotes for it from four vendors, in one
# headless Claude Code session. Run it from a text-to-cad checkout, with fab
# built (npm run build --workspace @cad/fab) and cad, claude and Chrome installed.
#
# Running it is your consent to upload the part the agent makes to JLCPCB
# (JLC3DP), PCBWay, Craftcloud and Sculpteo, and it accepts Sculpteo's API terms.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../../.." && pwd)
work=$(mktemp -d)
# Put this checkout's fab on the PATH for the session.
mkdir "$work/bin"
printf '#!/bin/sh\nexec node "%s/packages/fab/dist/bin.js" "$@"\n' "$root" > "$work/bin/fab"
chmod +x "$work/bin/fab"
export PATH="$work/bin:$PATH"
export FAB_JLCPCB_ALLOW_BROWSER=1 FAB_PCBWAY_ALLOW_BROWSER=1
export FAB_CRAFTCLOUD_ALLOW_BROWSER=1 FAB_SCULPTEO_ACCEPT_TERMS=1
cd "$work"
echo "Working in $work" >&2
claude -p "$(cat "$here/prompt.txt")" \
  --plugin-dir "$root" \
  --permission-mode acceptEdits \
  --allowedTools Skill Read Write Edit Glob Grep "Bash(cad:*)" "Bash(fab:*)"
