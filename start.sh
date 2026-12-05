#!/usr/bin/env bash
# Start CToD from source (Git Bash on Windows), in the background; output goes to todo_app/log.
# Missing or too old dependencies from requirements.txt are installed first (pip, for this Python).
#
# Usage: ./start.sh [--check]     --check: only check / install the dependencies, do not start
# Env:   PYTHON=<path to python.exe>   (default: python on PATH)
#        PIP_INDEX=<url>               pip source for the install (default: Tsinghua mirror;
#                                      set to "" to use the official PyPI)
set -euo pipefail

cd "$(dirname "$0")"
PYTHON="${PYTHON:-python}"
# Use a fast mirror for the big wheels (PySide6 is ~100 MB). An explicit PIP_INDEX_URL wins; the
# default is only a fallback, so `PIP_INDEX= ./start.sh` still installs from the official PyPI.
PIP_INDEX="${PIP_INDEX-https://pypi.tuna.tsinghua.edu.cn/simple}"
PIP_ARGS=()
if [[ -z "${PIP_INDEX_URL:-}" && -n "$PIP_INDEX" ]]; then
    PIP_ARGS=(--index-url "$PIP_INDEX")
fi
CHECK_ONLY=0
for arg in "$@"; do
    case "$arg" in
        --check) CHECK_ONLY=1 ;;
        -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "Python not found: $PYTHON (install Python 3.9+ or set PYTHON=<path to python.exe>)" >&2
    exit 1
fi
if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
    echo "Python 3.9 or newer is needed: $("$PYTHON" --version 2>&1)" >&2
    exit 1
fi

# Requirements of this platform (markers such as sys_platform == "win32") that are not installed
# or older than required, one per line. Test-only tools are not needed to run the app.
missing_requirements() {
    "$PYTHON" - <<'EOF'
import re
import sys
from importlib import metadata

TEST_ONLY = {"pytest"}


def version_tuple(text):
    return tuple(int(part) for part in re.findall(r"\d+", text)[:4])


for line in open("requirements.txt", encoding="utf-8"):
    line = line.split("#", 1)[0].strip()
    if not line:
        continue
    spec, _, marker = line.partition(";")
    spec = spec.strip()
    if marker.strip() and not eval(marker, {"__builtins__": {}}, {"sys_platform": sys.platform}):
        continue
    name, _, minimum = re.match(r"([A-Za-z0-9_.\-]+)\s*(>=\s*(\S+))?", spec).groups()
    if name.lower() in TEST_ONLY:
        continue
    try:
        installed = metadata.version(name)
    except metadata.PackageNotFoundError:
        print(spec)
        continue
    if minimum and version_tuple(installed) < version_tuple(minimum):
        print(spec)
EOF
}

echo "==> Checking dependencies ($("$PYTHON" --version 2>&1))"
MISSING="$(missing_requirements | tr -d '\r')"
if [[ -n "$MISSING" ]]; then
    echo "Installing (source: ${PIP_INDEX_URL:-${PIP_INDEX:-https://pypi.org/simple}}):"
    echo "$MISSING" | sed 's/^/    /'
    if ! "$PYTHON" -m pip --version >/dev/null 2>&1; then
        "$PYTHON" -m ensurepip --upgrade
    fi
    mapfile -t SPECS <<< "$MISSING"
    if ! "$PYTHON" -m pip install ${PIP_ARGS[@]+"${PIP_ARGS[@]}"} "${SPECS[@]}"; then
        echo "Installing the dependencies failed (see above); not starting." >&2
        exit 1
    fi
    MISSING="$(missing_requirements | tr -d '\r')"
    if [[ -n "$MISSING" ]]; then
        echo "Still missing after installing: $MISSING" >&2
        exit 1
    fi
else
    echo "All dependencies are installed."
fi

if [[ "$CHECK_ONLY" -eq 1 ]]; then
    exit 0
fi

echo "==> Starting CToD (output: $(pwd -W 2>/dev/null || pwd)/log)"
# cmd needs a Windows path without quotes (Git Bash would escape them as \"): use the short (8.3)
# form if the path has spaces.
PYTHON_EXE="$(command -v "$PYTHON")"
PYTHON_WIN="$(cygpath -w "$PYTHON_EXE")"
if [[ "$PYTHON_WIN" == *" "* ]]; then
    PYTHON_WIN="$(cygpath -d "$PYTHON_EXE")"
fi
cmd //C "start /b $PYTHON_WIN main.py > log 2>&1"