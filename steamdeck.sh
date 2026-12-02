#!/usr/bin/env sh
# Run from an extracted EliteLab source archive in Steam Deck Desktop Mode.
cd "$(dirname "$0")" || exit 1
lab_python=
if [ "${1:-}" = "--python" ]; then
  [ "$#" -ge 2 ] || { printf '%s\n' '--python needs an absolute interpreter path.' >&2; exit 1; }
  lab_python=$2
  shift 2
else
  for lab_candidate in "$PWD/runtime/bin/python3" python3 "$HOME/.local/share/elitelab-runtime/python/bin/python3" python; do
    if command -v "$lab_candidate" >/dev/null 2>&1 &&
       "$lab_candidate" -c 'import sys, ssl, sqlite3; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
      lab_python=$(command -v "$lab_candidate")
      break
    fi
  done
fi
if [ -z "$lab_python" ] || ! "$lab_python" -c 'import sys, ssl, sqlite3; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
  printf '%s\n' 'Python 3.10+ with ssl and sqlite3 is required. No system files were changed.' \
    'Download the EliteLab Steam Deck archive with bundled Python, or see docs/STEAM-DECK.md for a user-local runtime.' \
    'Then run: sh steamdeck.sh --python /absolute/path/to/python3' >&2
  exit 1
fi
[ "$#" -gt 0 ] || set -- install
exec "$lab_python" -E -s -m elitelab.steamdeck "$@"
