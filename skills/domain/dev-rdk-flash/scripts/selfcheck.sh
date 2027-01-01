#!/usr/bin/env sh
set -eu
dir=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
for python in python3 python; do
    if command -v "$python" >/dev/null 2>&1 && "$python" -I -B -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
        exec "$python" -I -B -X utf8 "$dir/../tests/test_flash.py"
    fi
done
echo "Python 3.10+ required" >&2
exit 1
