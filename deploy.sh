#!/usr/bin/env bash
# Build CToD with pyside6-deploy (run from Git Bash on Windows).
#
# Usage: ./deploy.sh [--dist | --onefile] [--console] [--skip-tests]
#   --dist        standalone folder CToD.dist/CToD.exe (default); ship the whole folder
#   --onefile     single CToD.exe (may be flagged by antivirus when the console is hidden)
#   --console     show a console window (black box) next to the app; hidden by default
#   --skip-tests  do not run pytest before building
# Env:   PYTHON=<path to python.exe>   (default: repo .venv, then python on PATH)
set -euo pipefail

cd "$(dirname "$0")"

MODE=standalone
CONSOLE_MODE=disable
SKIP_TESTS=0
for arg in "$@"; do
    case "$arg" in
        --dist) MODE=standalone ;;
        --onefile) MODE=onefile ;;
        --console) CONSOLE_MODE=force ;;
        --skip-tests) SKIP_TESTS=1 ;;
        -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

if [[ -z "${PYTHON:-}" ]]; then
    for candidate in ../.venv/Scripts/python.exe .venv/Scripts/python.exe; do
        if [[ -x "$candidate" ]]; then PYTHON="$candidate"; break; fi
    done
fi
PYTHON="${PYTHON:-python}"

# PySide6 tools next to the chosen Python, falling back to PATH.
find_tool() {
    local tool="$(dirname "$PYTHON")/$1.exe"
    if [[ ! -x "$tool" ]]; then
        tool="$(command -v "$1" || true)"
    fi
    if [[ -z "$tool" ]]; then
        echo "$1 not found; install PySide6 for $PYTHON" >&2
        exit 1
    fi
    echo "$tool"
}
DEPLOY="$(find_tool pyside6-deploy)"
LRELEASE="$(find_tool pyside6-lrelease)"
RCC="$(find_tool pyside6-rcc)"

SPEC=pysidedeploy.spec
APP_NAME="$(sed -n 's/^title = //p' "$SPEC" | tr -d '\r')"
APP_NAME="${APP_NAME:-CToD}"
DIST="$APP_NAME.dist"
if [[ "$MODE" == standalone ]]; then
    EXE="$DIST/$APP_NAME.exe"
else
    EXE="$APP_NAME.exe"
fi

echo "Python:         $PYTHON"
echo "pyside6-deploy: $DEPLOY"
echo "Mode:           $MODE (console: $CONSOLE_MODE)"
echo "Version:        $(sed -n 's/^__version__ = "\(.*\)".*/\1/p' todo/__init__.py | tr -d '\r')"

echo "==> Compiling translations"
"$LRELEASE" i18n/*.ts
# Embedded as a Python module so they also reach iOS builds (which only copy .py/QML files).
"$RCC" i18n/translations.qrc -o todo/translations_rc.py

if [[ "$SKIP_TESTS" -eq 0 ]]; then
    echo "==> Running tests"
    "$PYTHON" -m pytest -q
fi

echo "==> Cleaning"
# pyside6-deploy bundles every subfolder, so remove caches and previous output.
find . -name __pycache__ -type d -prune -exec rm -rf {} +
# Removes every *.dist / *.exe, including output built under an earlier app name.
rm -rf .pytest_cache deployment ./*.dist ./*.exe

# The spec is modified for this build (mode/console) and pyside6-deploy also rewrites
# python_path/icon with absolute local paths; restore the original spec afterwards.
SPEC_BACKUP="$(mktemp)"
cp "$SPEC" "$SPEC_BACKUP"
trap 'cp "$SPEC_BACKUP" "$SPEC"; rm -f "$SPEC_BACKUP"' EXIT

# pyside6-deploy takes the mode from the spec (it overrides --mode), and Nuitka options only from extra_args.
EXTRA_ARGS="$(sed -n 's/^extra_args = //p' "$SPEC" | tr -d '\r' \
    | sed -E 's/(^| )--windows-console-mode=[^ ]*//g; s/(^| )--output-filename=[^ ]*//g; s/^ +//')"
EXTRA_ARGS="$EXTRA_ARGS --windows-console-mode=$CONSOLE_MODE"
# Version and author (todo/__init__.py) in the executable's file properties.
VERSION="$(sed -n 's/^__version__ = "\(.*\)".*/\1/p' todo/__init__.py | tr -d '\r')"
AUTHOR="$(sed -n 's/^__author__ = "\(.*\)".*/\1/p' todo/__init__.py | tr -d '\r')"
EXTRA_ARGS="$EXTRA_ARGS --product-name=$APP_NAME --file-version=$VERSION --product-version=$VERSION --company-name=$AUTHOR"
if [[ "$MODE" == standalone ]]; then
    # Onefile must keep Nuitka's default name (main.exe), which pyside6-deploy then copies to $APP_NAME.exe.
    EXTRA_ARGS="$EXTRA_ARGS --output-filename=$APP_NAME.exe"
fi
sed -i -E \
    -e "/^\[nuitka\]/,/^\[/ s|^mode = .*|mode = $MODE|" \
    -e "s|^extra_args = .*|extra_args = $EXTRA_ARGS|" \
    "$SPEC"

echo "==> Building $APP_NAME"
# main.py must be passed explicitly, otherwise the QML files are not bundled.
"$DEPLOY" main.py -c "$SPEC" -f

if [[ ! -f "$EXE" ]]; then
    echo "Build failed: $EXE not produced" >&2
    exit 1
fi
if [[ "$MODE" == standalone ]]; then
    echo "==> Done: $(pwd)/$EXE (folder $(du -sh "$DIST" | cut -f1))"
else
    echo "==> Done: $(pwd)/$EXE ($(du -h "$EXE" | cut -f1))"
fi
