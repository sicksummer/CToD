#!/usr/bin/env bash
# Build CToD for Windows with pyside6-deploy, or deploy the browser version (web_server.py + web/)
# to a Linux / Raspberry Pi host over ssh.
#
# Usage: ./deploy.sh [windows|web] [options]
#   The target may also be given as -t/--target and defaults to windows.
#
# Windows (pyside6-deploy; run from Git Bash on Windows):
#   --dist                   standalone folder CToD.dist/CToD.exe (default); ship the folder
#   --onefile                single CToD.exe (may be flagged by antivirus without a console)
#   --console                show a console window (black box) next to the app; hidden by default
#   --skip-tests             do not run pytest before building
#
# Web (deploy to a Linux / Raspberry Pi host over ssh; replaces <dir>/app and restarts the service):
#   --web-host HOST          ssh host (or set WEB_HOST; required)
#   --web-user USER          ssh user (or set WEB_USER; required)
#   --web-ssh-port PORT      ssh port (default 22; or set WEB_SSH_PORT)
#   --web-dir DIR            server folder holding app/, venv/ and data/ (default ctod-web under the ssh user's
#                            home; relative paths are under the remote home; or set WEB_DIR)
#   --web-service NAME       systemd service to restart (default ctod-web; or set WEB_SERVICE)
#   --dry-run                print what would be deployed without deploying
#   The remote app folder is replaced as a whole (the data folder and venv are left alone); sudo is
#   used for `systemctl restart`, so an ssh key and a passwordless sudo rule for that service make
#   the deploy non-interactive. Put WEB_HOST/WEB_USER in .deploy.local to avoid passing them.
#
# Common:
#   -h, --help               show this help
# Env: PYTHON, WEB_HOST, WEB_USER, WEB_SSH_PORT, WEB_DIR, WEB_SERVICE
# ./.deploy.local (not committed) is sourced first for machine-local settings.
set -euo pipefail

cd "$(dirname "$0")"

# Print the comment block above as help.
usage() {
    awk 'NR > 1 { if ($0 !~ /^#/) exit; sub(/^# ?/, ""); print }' "$0"
}

die() {
    echo "$*" >&2
    exit 2
}

need_value() {
    if [[ $# -lt 2 || -z "$2" ]]; then
        die "Missing value for $1"
    fi
}

SPEC=pysidedeploy.spec
APP_NAME="$(sed -n 's/^title = //p' "$SPEC" | tr -d '\r')"
APP_NAME="${APP_NAME:-CToD}"
VERSION="$(sed -n 's/^__version__ = "\(.*\)".*/\1/p' ctod/__init__.py | tr -d '\r')"
AUTHOR="$(sed -n 's/^__author__ = "\(.*\)".*/\1/p' ctod/__init__.py | tr -d '\r')"

TARGET=windows
WIN_MODE=standalone
WIN_MODE_SET=0
CONSOLE_MODE=disable
CONSOLE_SET=0
DRY_RUN=0
SKIP_TESTS=0
SKIP_TESTS_SET=0
WEB_HOST="${WEB_HOST:-}"
WEB_USER="${WEB_USER:-}"
WEB_SSH_PORT="${WEB_SSH_PORT:-22}"
WEB_DIR="${WEB_DIR:-ctod-web}"
WEB_SERVICE="${WEB_SERVICE:-ctod-web}"
WEB_OPT_SET=0

# Machine-local settings (web host/user) belong in .deploy.local, which is not committed.
if [[ -f .deploy.local ]]; then
    . ./.deploy.local
fi

while [[ $# -gt 0 ]]; do
    case "$1" in
        windows|desktop|win) TARGET=windows ;;
        web|pi|raspberrypi) TARGET=web ;;
        -t|--target) need_value "$1" "${2:-}"; TARGET="$2"; shift ;;
        --target=*) TARGET="${1#*=}" ;;
        --dist) WIN_MODE=standalone; WIN_MODE_SET=1 ;;
        --onefile) WIN_MODE=onefile; WIN_MODE_SET=1 ;;
        --console) CONSOLE_MODE=force; CONSOLE_SET=1 ;;
        --web-host) need_value "$1" "${2:-}"; WEB_HOST="$2"; WEB_OPT_SET=1; shift ;;
        --web-host=*) WEB_HOST="${1#*=}"; WEB_OPT_SET=1 ;;
        --web-user) need_value "$1" "${2:-}"; WEB_USER="$2"; WEB_OPT_SET=1; shift ;;
        --web-user=*) WEB_USER="${1#*=}"; WEB_OPT_SET=1 ;;
        --web-ssh-port) need_value "$1" "${2:-}"; WEB_SSH_PORT="$2"; WEB_OPT_SET=1; shift ;;
        --web-ssh-port=*) WEB_SSH_PORT="${1#*=}"; WEB_OPT_SET=1 ;;
        --web-dir) need_value "$1" "${2:-}"; WEB_DIR="$2"; WEB_OPT_SET=1; shift ;;
        --web-dir=*) WEB_DIR="${1#*=}"; WEB_OPT_SET=1 ;;
        --web-service) need_value "$1" "${2:-}"; WEB_SERVICE="$2"; WEB_OPT_SET=1; shift ;;
        --web-service=*) WEB_SERVICE="${1#*=}"; WEB_OPT_SET=1 ;;
        --dry-run) DRY_RUN=1 ;;
        --skip-tests) SKIP_TESTS=1; SKIP_TESTS_SET=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "Unknown target or option: $1 (see --help)" ;;
    esac
    shift
done

case "$TARGET" in
    windows|desktop|win) TARGET=windows ;;
    web) ;;
    *) die "Unknown target '$TARGET' (use windows or web)" ;;
esac

# Reject options that belong to another target instead of silently ignoring them.
if [[ "$TARGET" == windows ]]; then
    [[ "$WEB_OPT_SET" -eq 0 ]] || die "--web-*: only for the web target"
    [[ "$DRY_RUN" -eq 0 ]] || die "--dry-run: only for the web target"
else
    [[ "$WIN_MODE_SET" -eq 0 ]] || die "--dist/--onefile: only for the windows target"
    [[ "$CONSOLE_SET" -eq 0 ]] || die "--console: only for the windows target"
    [[ "$SKIP_TESTS_SET" -eq 0 ]] || die "--skip-tests: only for the windows target"
fi

if [[ -z "${PYTHON:-}" ]]; then
    if [[ "$TARGET" == windows ]]; then
        for candidate in ../.venv/Scripts/python.exe .venv/Scripts/python.exe; do
            if [[ -x "$candidate" ]]; then PYTHON="$candidate"; break; fi
        done
    elif command -v python3 >/dev/null 2>&1; then
        PYTHON=python3
    else
        PYTHON=python
    fi
fi
PYTHON="${PYTHON:-python}"

# PySide6 tools next to the chosen Python, falling back to PATH.
find_tool() {
    local name="$1" candidate
    candidate="$(dirname "$PYTHON")/$name.exe"
    if [[ ! -x "$candidate" ]]; then
        candidate="$(command -v "$name" || true)"
        # Git Bash prints native executables without the .exe suffix, which Windows cannot
        # execute directly; use the real file next to it.
        if [[ -n "$candidate" && "$candidate" != *.exe && -f "$candidate.exe" ]]; then
            candidate="$candidate.exe"
        fi
    fi
    if [[ -z "$candidate" ]]; then
        echo "$name not found; install PySide6 for $PYTHON" >&2
        exit 1
    fi
    echo "$candidate"
}

compile_translations() {
    echo "==> Compiling translations"
    "$LRELEASE" i18n/*.ts
    # Embedded as a Python module (a Qt resource) so the app carries its translations without
    # extra data files.
    "$RCC" i18n/translations.qrc -o ctod/common/translations_rc.py
}

run_tests() {
    if [[ "$SKIP_TESTS" -eq 0 ]]; then
        echo "==> Running tests"
        "$PYTHON" -m pytest -q
    fi
}

# The spec is modified for a build (mode) and the tools also write absolute local paths into it;
# restore the committed version when the script exits.
SPEC_BACKUP=""
backup_spec() {
    SPEC_BACKUP="$(mktemp "${TMPDIR:-/tmp}/ctod-spec.XXXXXX")"
    cp "$SPEC" "$SPEC_BACKUP"
    trap 'cp "$SPEC_BACKUP" "$SPEC"; rm -f "$SPEC_BACKUP"' EXIT
}

deploy_windows() {
    DEPLOY="$(find_tool pyside6-deploy)"
    LRELEASE="$(find_tool pyside6-lrelease)"
    RCC="$(find_tool pyside6-rcc)"
    DIST="$APP_NAME.dist"
    local exe
    if [[ "$WIN_MODE" == standalone ]]; then
        exe="$DIST/$APP_NAME.exe"
    else
        exe="$APP_NAME.exe"
    fi

    echo "Python:         $PYTHON"
    echo "pyside6-deploy: $DEPLOY"
    echo "Mode:           $WIN_MODE (console: $CONSOLE_MODE)"
    echo "Version:        $VERSION"

    compile_translations
    run_tests

    echo "==> Cleaning"
    # pyside6-deploy bundles every subfolder, so remove caches and previous output.
    find . -name __pycache__ -type d -prune -exec rm -rf {} +
    # Removes every *.dist / *.exe, including output built under an earlier app name.
    rm -rf .pytest_cache deployment ./*.dist ./*.exe

    backup_spec
    # pyside6-deploy takes the mode from the spec (it overrides --mode), and Nuitka options
    # only from extra_args.
    local extra_args
    extra_args="$(sed -n 's/^extra_args = //p' "$SPEC" | tr -d '\r' \
        | sed -E 's/(^| )--windows-console-mode=[^ ]*//g; s/(^| )--output-filename=[^ ]*//g; s/^ +//')"
    extra_args="$extra_args --windows-console-mode=$CONSOLE_MODE"
    # Version and author (ctod/__init__.py) in the executable's file properties.
    extra_args="$extra_args --product-name=$APP_NAME --file-version=$VERSION --product-version=$VERSION --company-name=$AUTHOR"
    if [[ "$WIN_MODE" == standalone ]]; then
        # Onefile must keep Nuitka's default name (main.exe), which pyside6-deploy then copies
        # to $APP_NAME.exe.
        extra_args="$extra_args --output-filename=$APP_NAME.exe"
    fi
    sed -i -E \
        -e "/^\[nuitka\]/,/^\[/ s|^mode = .*|mode = $WIN_MODE|" \
        -e "s|^extra_args = .*|extra_args = $extra_args|" \
        "$SPEC"

    echo "==> Building $APP_NAME"
    # main.py must be passed explicitly, otherwise the QML files are not bundled.
    "$DEPLOY" main.py -c "$SPEC" -f

    if [[ ! -f "$exe" ]]; then
        echo "Build failed: $exe not produced" >&2
        exit 1
    fi
    if [[ "$WIN_MODE" == standalone ]]; then
        echo "==> Done: $(pwd)/$exe (folder $(du -sh "$DIST" | cut -f1))"
    else
        echo "==> Done: $(pwd)/$exe ($(du -h "$exe" | cut -f1))"
    fi
}

deploy_web() {
    if [[ -z "$WEB_HOST" ]]; then
        die "web target needs a host: pass --web-host HOST or set WEB_HOST (for example in .deploy.local)"
    fi
    if [[ -z "$WEB_USER" ]]; then
        die "web target needs a user: pass --web-user USER or set WEB_USER (for example in .deploy.local)"
    fi
    case "$WEB_SSH_PORT" in
        ''|*[!0-9]*) die "Invalid ssh port '$WEB_SSH_PORT'" ;;
    esac
    [[ "$WEB_SERVICE" =~ ^[A-Za-z0-9_.@-]+$ ]] || die "Invalid service name '$WEB_SERVICE'"
    [[ "$WEB_DIR" =~ ^[A-Za-z0-9_./~-]+$ ]] || die "Invalid web directory '$WEB_DIR' (letters, digits and _ . / ~ - only)"

    local tool path
    for tool in ssh scp tar; do
        if ! command -v "$tool" >/dev/null 2>&1; then
            die "$tool not found; install the OpenSSH client and tar"
        fi
    done
    local -a files=(web_server.py ctod/__init__.py ctod/common ctod/platform/__init__.py ctod/platform/web
        web i18n/ctod_zh_CN.ts res/wawaj.png)
    for path in "${files[@]}"; do
        [[ -e "$path" ]] || die "Missing $path (run deploy.sh from the project folder)"
    done

    local remote_base
    case "$WEB_DIR" in
        "~") remote_base='$HOME' ;;
        "~/"*) remote_base="\$HOME/${WEB_DIR#\~/}" ;;
        /*) remote_base="$WEB_DIR" ;;
        *) remote_base="\$HOME/$WEB_DIR" ;;
    esac

    echo "Host:       $WEB_USER@$WEB_HOST (ssh port $WEB_SSH_PORT)"
    echo "Server dir: $WEB_DIR (app, venv, data)"
    echo "Service:    $WEB_SERVICE"
    echo "Version:    $VERSION"

    if [[ "$DRY_RUN" -eq 1 ]]; then
        echo "==> Would replace $WEB_DIR/app on $WEB_USER@$WEB_HOST with:"
        printf '    %s\n' "${files[@]}"
        echo "    and restart the $WEB_SERVICE service"
        exit 0
    fi

    local archive remote_archive
    archive="$(mktemp "${TMPDIR:-/tmp}/ctod-web.XXXXXX")" || die "mktemp failed"
    echo "==> Packing web files"
    if ! tar -czf "$archive" --exclude='__pycache__' --exclude='*.pyc' --exclude='*.pyo' "${files[@]}"; then
        rm -f "$archive"
        die "tar failed"
    fi
    remote_archive="/tmp/ctod-web-deploy-$$.tar.gz"
    echo "==> Uploading to $WEB_USER@$WEB_HOST"
    if ! scp -q -P "$WEB_SSH_PORT" "$archive" "$WEB_USER@$WEB_HOST:$remote_archive"; then
        rm -f "$archive"
        die "scp failed"
    fi
    rm -f "$archive"

    # Replace app/ in one go: unpack into app.new, move the old app to app.old, swap, and put the
    # old app back if the swap fails. The venv/ and data/ folders next to app/ are left untouched.
    # -tt gives sudo a terminal so it can ask for a password when the rule is not NOPASSWD.
    local remote_cmd
    remote_cmd="set -e; \
rm -rf \"$remote_base/app.new\"; \
mkdir -p \"$remote_base/app.new\"; \
tar -xzf '$remote_archive' -C \"$remote_base/app.new\"; \
rm -f '$remote_archive'; \
if [ -d \"$remote_base/app\" ]; then rm -rf \"$remote_base/app.old\"; mv \"$remote_base/app\" \"$remote_base/app.old\"; fi; \
if ! mv \"$remote_base/app.new\" \"$remote_base/app\"; then if [ -d \"$remote_base/app.old\" ]; then mv \"$remote_base/app.old\" \"$remote_base/app\"; fi; exit 1; fi; \
rm -rf \"$remote_base/app.old\"; \
sudo systemctl restart '$WEB_SERVICE'; \
systemctl is-active --quiet '$WEB_SERVICE'; \
echo '==> Service $WEB_SERVICE restarted'"
    echo "==> Installing and restarting $WEB_SERVICE"
    if ! ssh -tt -p "$WEB_SSH_PORT" "$WEB_USER@$WEB_HOST" "$remote_cmd"; then
        die "remote install failed (check sudo for 'systemctl restart $WEB_SERVICE')"
    fi
    echo "==> Done: $WEB_USER@$WEB_HOST:$WEB_DIR/app"
}

case "$TARGET" in
    windows) deploy_windows ;;
    web) deploy_web ;;
esac
