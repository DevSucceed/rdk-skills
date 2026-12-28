#!/usr/bin/env sh
set -eu
here=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
for python in python3 python; do
    if command -v "$python" >/dev/null 2>&1 && "$python" -IB -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        exec "$python" -I -B "$here/selfcheck.py"
    fi
done
echo "dev-rdk-doc-jira-helper requires Python 3.10 or newer." >&2
exit 1
