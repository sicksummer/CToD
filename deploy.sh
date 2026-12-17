#!/usr/bin/env bash
# Build CToD for Windows, Android or iOS with the matching pyside6 deploy tool, or deploy the
# browser version (web_server.py + web/) to a Linux / Raspberry Pi host over ssh.
#
# Usage: ./deploy.sh [windows|android|ios|web] [options]
#   The target may also be given as -t/--target and defaults to windows.
#
# Windows (pyside6-deploy; run from Git Bash on Windows):
#   --dist                   standalone folder CToD.dist/CToD.exe (default); ship the folder
#   --onefile                single CToD.exe (may be flagged by antivirus without a console)
#   --console                show a console window (black box) next to the app; hidden by default
#
# Android (pyside6-android-deploy; needs Linux or macOS): on Windows, run it from Git Bash/MSYS2 and
# the build is handed to WSL2 automatically (same command, the APK still lands in this folder).
#   --release                build a release .aab instead of a debug .apk
#   --arch ARCH              aarch64 (real devices, default) or x86_64 (emulator)
#   --wheel-pyside=PATH      PySide6 Android wheel (or set WHEEL_PYSIDE; default: newest in ~/wheels)
#   --wheel-shiboken=PATH    shiboken6 Android wheel (or set WHEEL_SHIBOKEN; same default)
#   --keep-deployment-files  keep buildozer.spec and the generated build files
#   --install                install the built debug .apk on the connected device (adb install -r)
#   --adb PATH               adb to use for --install (or set ADB); looked up automatically by default
#
# iOS (pyside6-ios-deploy; macOS host; generates an Xcode project):
#   --team-id ID             Apple Developer Team ID for device builds (or set TEAM_ID)
#   --bundle-id ID           bundle identifier (default com.example.<app name>; or BUNDLE_ID)
#   --wheel-pyside=PATH      PySide6 iOS wheel (or set WHEEL_PYSIDE)
#   --wheel-shiboken=PATH    shiboken6 iOS wheel (or set WHEEL_SHIBOKEN)
#   --no-rubicon             do not fetch rubicon-objc for the iOS notifications
#
# Web (deploy to a Linux / Raspberry Pi host over ssh; replaces <dir>/app and restarts the service):
#   --web-host HOST          ssh host (or set WEB_HOST; required)
#   --web-user USER          ssh user (or set WEB_USER; required)
#   --web-ssh-port PORT      ssh port (default 22; or set WEB_SSH_PORT)
#   --web-dir DIR            server folder holding app/, venv/ and data/ (default ctod-web under the ssh user's
#                            home; relative paths are under the remote home; or set WEB_DIR)
#   --web-service NAME       systemd service to restart (default ctod-web; or set WEB_SERVICE)
#   The remote app folder is replaced as a whole (the data folder and venv are left alone); sudo is
#   used for `systemctl restart`, so an ssh key and a passwordless sudo rule for that service make
#   the deploy non-interactive. Put WEB_HOST/WEB_USER in .deploy.local to avoid passing them.
#
# Common:
#   --skip-tests             do not run pytest before building (windows, android, ios)
#   --dry-run                print what would be deployed without building (android, ios, web)
#   -h, --help               show this help
# Env: PYTHON, WHEEL_PYSIDE, WHEEL_SHIBOKEN, ARCH, TEAM_ID, BUNDLE_ID, ADB, WSL_DISTRO, WSL_VENV,
#      WEB_HOST, WEB_USER, WEB_SSH_PORT, WEB_DIR, WEB_SERVICE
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
ANDROID_MODE=debug
ANDROID_MODE_SET=0
ARCH="${ARCH:-aarch64}"
ARCH_SET=0
KEEP_DEPLOYMENT=0
KEEP_SET=0
INSTALL_APK=0
INSTALL_SET=0
ADB="${ADB:-}"
ADB_SET=0
DRY_RUN=0
SKIP_TESTS=0
SKIP_TESTS_SET=0
WHEEL_PYSIDE="${WHEEL_PYSIDE:-}"
WHEEL_SHIBOKEN="${WHEEL_SHIBOKEN:-}"
TEAM_ID="${TEAM_ID:-}"
BUNDLE_ID="${BUNDLE_ID:-}"
TEAM_SET=0
BUNDLE_SET=0
RUBICON=1
RUBICON_SET=0
DELEGATED_TO_WSL=0
WEB_HOST="${WEB_HOST:-}"
WEB_USER="${WEB_USER:-}"
WEB_SSH_PORT="${WEB_SSH_PORT:-22}"
WEB_DIR="${WEB_DIR:-ctod-web}"
WEB_SERVICE="${WEB_SERVICE:-ctod-web}"
WEB_OPT_SET=0
RAW_ARGS=("$@")

# Machine-local settings (adb, WSL distro, wheel paths, web host/user) belong in .deploy.local,
# which is not committed: the same file is readable from Windows and from WSL.
if [[ -f .deploy.local ]]; then
    . ./.deploy.local
fi

while [[ $# -gt 0 ]]; do
    case "$1" in
        windows|desktop|win) TARGET=windows ;;
        android) TARGET=android ;;
        ios) TARGET=ios ;;
        web|pi|raspberrypi) TARGET=web ;;
        -t|--target) need_value "$1" "${2:-}"; TARGET="$2"; shift ;;
        --target=*) TARGET="${1#*=}" ;;
        --dist) WIN_MODE=standalone; WIN_MODE_SET=1 ;;
        --onefile) WIN_MODE=onefile; WIN_MODE_SET=1 ;;
        --console) CONSOLE_MODE=force; CONSOLE_SET=1 ;;
        --release) ANDROID_MODE=release; ANDROID_MODE_SET=1 ;;
        --debug) ANDROID_MODE=debug; ANDROID_MODE_SET=1 ;;
        --arch) need_value "$1" "${2:-}"; ARCH="$2"; ARCH_SET=1; shift ;;
        --arch=*) ARCH="${1#*=}"; ARCH_SET=1 ;;
        --keep-deployment-files) KEEP_DEPLOYMENT=1; KEEP_SET=1 ;;
        --install) INSTALL_APK=1; INSTALL_SET=1 ;;
        --adb) need_value "$1" "${2:-}"; ADB="$2"; ADB_SET=1; shift ;;
        --adb=*) ADB="${1#*=}"; ADB_SET=1 ;;
        --wheel-pyside) need_value "$1" "${2:-}"; WHEEL_PYSIDE="$2"; shift ;;
        --wheel-pyside=*) WHEEL_PYSIDE="${1#*=}" ;;
        --wheel-shiboken) need_value "$1" "${2:-}"; WHEEL_SHIBOKEN="$2"; shift ;;
        --wheel-shiboken=*) WHEEL_SHIBOKEN="${1#*=}" ;;
        --team-id) need_value "$1" "${2:-}"; TEAM_ID="$2"; TEAM_SET=1; shift ;;
        --team-id=*) TEAM_ID="${1#*=}"; TEAM_SET=1 ;;
        --bundle-id) need_value "$1" "${2:-}"; BUNDLE_ID="$2"; BUNDLE_SET=1; shift ;;
        --bundle-id=*) BUNDLE_ID="${1#*=}"; BUNDLE_SET=1 ;;
        --no-rubicon) RUBICON=0; RUBICON_SET=1 ;;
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
        --delegated) DELEGATED_TO_WSL=1 ;;   # internal: this run was handed over by WSL delegation
        -h|--help) usage; exit 0 ;;
        *) die "Unknown target or option: $1 (see --help)" ;;
    esac
    shift
done

case "$TARGET" in
    windows|desktop|win) TARGET=windows ;;
    android|ios|web) ;;
    *) die "Unknown target '$TARGET' (use windows, android, ios or web)" ;;
esac

# Reject options that belong to another target instead of silently ignoring them.
if [[ "$TARGET" == windows ]]; then
    [[ "$ANDROID_MODE_SET" -eq 0 ]] || die "--release/--debug: only for the android target"
    [[ "$ARCH_SET" -eq 0 ]] || die "--arch: only for the android target"
    [[ "$KEEP_SET" -eq 0 ]] || die "--keep-deployment-files: only for the android target"
    [[ "$INSTALL_SET" -eq 0 && "$ADB_SET" -eq 0 ]] || die "--install/--adb: only for the android target"
    [[ "$TEAM_SET" -eq 0 ]] || die "--team-id: only for the ios target"
    [[ "$BUNDLE_SET" -eq 0 ]] || die "--bundle-id: only for the ios target"
    [[ "$RUBICON_SET" -eq 0 ]] || die "--no-rubicon: only for the ios target"
    [[ "$WEB_OPT_SET" -eq 0 ]] || die "--web-*: only for the web target"
    [[ "$DRY_RUN" -eq 0 ]] || die "--dry-run: only for the android, ios and web targets"
    [[ -z "$WHEEL_PYSIDE$WHEEL_SHIBOKEN" ]] || die "--wheel-pyside/--wheel-shiboken: only for android and ios"
elif [[ "$TARGET" == android ]]; then
    [[ "$WIN_MODE_SET" -eq 0 ]] || die "--dist/--onefile: only for the windows target"
    [[ "$CONSOLE_SET" -eq 0 ]] || die "--console: only for the windows target"
    [[ "$TEAM_SET" -eq 0 ]] || die "--team-id: only for the ios target"
    [[ "$BUNDLE_SET" -eq 0 ]] || die "--bundle-id: only for the ios target"
    [[ "$RUBICON_SET" -eq 0 ]] || die "--no-rubicon: only for the ios target"
    [[ "$WEB_OPT_SET" -eq 0 ]] || die "--web-*: only for the web target"
elif [[ "$TARGET" == ios ]]; then
    [[ "$WIN_MODE_SET" -eq 0 ]] || die "--dist/--onefile: only for the windows target"
    [[ "$CONSOLE_SET" -eq 0 ]] || die "--console: only for the windows target"
    [[ "$ANDROID_MODE_SET" -eq 0 ]] || die "--release/--debug: only for the android target"
    [[ "$ARCH_SET" -eq 0 ]] || die "--arch: only for the android target"
    [[ "$KEEP_SET" -eq 0 ]] || die "--keep-deployment-files: only for the android target"
    [[ "$INSTALL_SET" -eq 0 && "$ADB_SET" -eq 0 ]] || die "--install/--adb: only for the android target"
    [[ "$WEB_OPT_SET" -eq 0 ]] || die "--web-*: only for the web target"
else
    [[ "$WIN_MODE_SET" -eq 0 ]] || die "--dist/--onefile: only for the windows target"
    [[ "$CONSOLE_SET" -eq 0 ]] || die "--console: only for the windows target"
    [[ "$ANDROID_MODE_SET" -eq 0 ]] || die "--release/--debug: only for the android target"
    [[ "$ARCH_SET" -eq 0 ]] || die "--arch: only for the android target"
    [[ "$KEEP_SET" -eq 0 ]] || die "--keep-deployment-files: only for the android target"
    [[ "$INSTALL_SET" -eq 0 && "$ADB_SET" -eq 0 ]] || die "--install/--adb: only for the android target"
    [[ "$TEAM_SET" -eq 0 ]] || die "--team-id: only for the ios target"
    [[ "$BUNDLE_SET" -eq 0 ]] || die "--bundle-id: only for the ios target"
    [[ "$RUBICON_SET" -eq 0 ]] || die "--no-rubicon: only for the ios target"
fi

# pyside6-android-deploy only runs on Linux or macOS. Running ./deploy.sh android from Windows
# (Git Bash / MSYS2) hands the build to WSL2 instead of failing: the project is mounted there, so
# the artifacts land in this same folder, and --install reaches the phone through the Windows adb.
# Only relative information is passed on (no paths), because MSYS rewrites absolute arguments.
delegate_android_to_wsl() {
    case "$(uname -s 2>/dev/null || true)" in
        MINGW*|MSYS*|CYGWIN*) ;;
        *) return 0 ;;
    esac
    if ! command -v wsl.exe >/dev/null 2>&1; then
        die "pyside6-android-deploy only runs on Linux or macOS, and wsl.exe was not found.
Install WSL2 (Ubuntu 22.04) and run ./deploy.sh android again."
    fi
    local distro="${WSL_DISTRO:-}"
    if [[ -z "$distro" ]]; then
        distro="$(wsl.exe -l -q 2>/dev/null | tr -d '\000\r' | awk 'NF {print; exit}' || true)"
    fi
    if [[ -z "$distro" ]]; then
        die "No WSL distribution found. Install one (wsl --install -d Ubuntu-22.04) or set WSL_DISTRO."
    fi
    local -a inner=(android)
    local skip=0 arg
    for arg in "$@"; do
        if [[ "$skip" -eq 1 ]]; then
            skip=0
            continue
        fi
        case "$arg" in
            -t|--target) skip=1 ;;
            --target=*) ;;
            android|windows|desktop|win|ios) ;;
            *) inner+=("$arg") ;;
        esac
    done
    inner+=(--delegated)
    echo "==> pyside6-android-deploy needs Linux: handing the build to WSL ($distro)"
    echo "    wsl -d $distro -- bash ./deploy.sh ${inner[*]}"
    # The script is run as a file (not through `bash -c`): MSYS mangles positional arguments that
    # follow an inline script, while plain arguments reach WSL unchanged.
    exec wsl.exe -d "$distro" -- bash ./deploy.sh "${inner[@]}"
}

if [[ "$TARGET" == android ]]; then
    delegate_android_to_wsl "${RAW_ARGS[@]}"
fi

PYTHON_GIVEN=0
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
else
    PYTHON_GIVEN=1
fi
PYTHON="${PYTHON:-python}"

# A build handed over from Windows uses the WSL virtualenv the android wheels were installed into.
# Its bin directory also goes on PATH: pyside6-android-deploy calls pyside6-qmlimportscanner by name.
if [[ "$PYTHON_GIVEN" -eq 0 && "$DELEGATED_TO_WSL" -eq 1 ]]; then
    for candidate in "${WSL_VENV:-$HOME/venvs/ctod-android}/bin/python" "$HOME/.venvs/ctod-android/bin/python"; do
        if [[ -x "$candidate" ]]; then
            PYTHON="$candidate"
            PATH="$(dirname "$candidate"):$PATH"
            # buildozer installs python-for-android's dependencies with pip --user unless it sees
            # VIRTUAL_ENV (which sourcing bin/activate would set), and --user fails inside a venv.
            VIRTUAL_ENV="$(cd "$(dirname "$candidate")/.." && pwd)"
            export VIRTUAL_ENV
            break
        fi
    done
fi

# PySide6 tools next to the chosen Python, falling back to PATH.
find_tool() {
    local name="$1" candidate
    candidate="$(dirname "$PYTHON")/$name"
    if [[ "$TARGET" == windows ]]; then
        candidate="$candidate.exe"
    fi
    if [[ ! -x "$candidate" ]]; then
        candidate="$(command -v "$name" || true)"
        # Git Bash prints native executables without the .exe suffix, which Windows cannot
        # execute directly; use the real file next to it.
        if [[ "$TARGET" == windows && -n "$candidate" && "$candidate" != *.exe && -f "$candidate.exe" ]]; then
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
    # Embedded as a Python module so they also reach iOS builds (which only copy .py/QML files).
    "$RCC" i18n/translations.qrc -o ctod/common/translations_rc.py
}

run_tests() {
    if [[ "$SKIP_TESTS" -eq 0 ]]; then
        echo "==> Running tests"
        "$PYTHON" -m pytest -q
    fi
}

# The spec is modified for a build (mode/arch/icon) and the tools also write absolute local
# paths into it; restore the committed version when the script exits.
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

# buildozer.spec is generated by pyside6-android-deploy --init; these settings are not part of
# pysidedeploy.spec (the tool does not write them), so they are added here.
patch_buildozer_spec() {
    "$PYTHON" - "$VERSION" <<'EOF'
import configparser
import os
import sys
from pathlib import Path

version = sys.argv[1]
spec = configparser.ConfigParser(interpolation=None)
spec.optionxform = str  # keep the option names as written
spec.read("buildozer.spec", encoding="utf-8")

app = spec["app"]
app["version"] = version
# Java sources: the activity subclass (alarm scheduling, notification permission) and the
# reminder code it uses (alarm scheduling, ringing service, notification).
app["android.add_src"] = "ctod/platform/android/java"
app["android.entrypoint"] = "org.ctod.ctod.CtodActivity"

permissions = [p.strip() for p in app.get("android.permissions", "").split(",") if p.strip()]
for extra in ("android.permission.INTERNET",
              "android.permission.ACCESS_NETWORK_STATE",
              "android.permission.POST_NOTIFICATIONS",
              "android.permission.SCHEDULE_EXACT_ALARM",
              "android.permission.USE_EXACT_ALARM",
              # the reminder rings from a media-playback foreground service
              "android.permission.FOREGROUND_SERVICE",
              "android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK",
              # the alarm screen opens over the lock screen, and the alarm vibrates
              "android.permission.USE_FULL_SCREEN_INTENT",
              "android.permission.VIBRATE"):
    if extra not in permissions:
        permissions.append(extra)
app["android.permissions"] = ", ".join(permissions)
app["android.accept_sdk_license"] = "True"

# Building inside the project folder (a Windows drive under WSL) is very slow; the build cache
# lives outside it by default.
build_dir = os.environ.get("CTOD_ANDROID_BUILD_DIR") or str(Path.home() / ".ctod-android-build")
spec["buildozer"]["build_dir"] = build_dir

with open("buildozer.spec", "w", encoding="utf-8") as handle:
    spec.write(handle)
EOF
    echo "Version:                $VERSION (buildozer.spec)"
}

# python-for-android cannot declare a <receiver> or an extra <service> in the manifest
# (extra_manifest_xml ends up inside <manifest>, extra_manifest_application_arguments only adds
# attributes) and it resets its own checkout on every run, so the reminder components are added to
# the generated manifest afterwards and gradle is run again on the result (incremental, well under
# a minute). The main activity also gets android:windowSoftInputMode="adjustResize": without it the
# window is shifted up for the keyboard (adjustPan), which pushes the page header under the status
# bar.
add_reminder_receiver() {
    local android_arch="$ARCH"
    if [[ "$android_arch" == aarch64 ]]; then
        android_arch=arm64-v8a
    fi
    local dist="$BUILD_DIR/android/platform/build-$android_arch/dists/$APP_NAME"
    if [[ ! -d "$dist" ]]; then
        echo "warning: $dist not found; reminders will not fire on the device." >&2
        return
    fi
    local changed
    changed="$("$PYTHON" - "$dist" <<'EOF'
import re
import sys
from pathlib import Path

components = (
    '        <activity android:name="org.ctod.ctod.ReminderAlarmActivity"\n'
    '                  android:exported="false"\n'
    '                  android:excludeFromRecents="true"\n'
    '                  android:launchMode="singleInstance"\n'
    '                  android:showWhenLocked="true"\n'
    '                  android:turnScreenOn="true"\n'
    '                  android:theme="@android:style/Theme.DeviceDefault.NoActionBar" />\n'
    '        <activity android:name="org.ctod.ctod.MapLinkActivity"\n'
    '                  android:exported="true"\n'
    '                  android:excludeFromRecents="true"\n'
    '                  android:noHistory="true"\n'
    '                  android:theme="@android:style/Theme.Translucent.NoTitleBar">\n'
    '            <intent-filter>\n'
    '                <action android:name="android.intent.action.VIEW" />\n'
    '                <category android:name="android.intent.category.DEFAULT" />\n'
    '                <category android:name="android.intent.category.BROWSABLE" />\n'
    '                <data android:scheme="ctod-map" />\n'
    '            </intent-filter>\n'
    '        </activity>\n'
    '        <activity android:name="org.ctod.ctod.ImagePickActivity"\n'
    '                  android:exported="true"\n'
    '                  android:excludeFromRecents="true"\n'
    '                  android:theme="@android:style/Theme.Translucent.NoTitleBar">\n'
    '            <intent-filter>\n'
    '                <action android:name="android.intent.action.VIEW" />\n'
    '                <category android:name="android.intent.category.DEFAULT" />\n'
    '                <category android:name="android.intent.category.BROWSABLE" />\n'
    '                <data android:scheme="ctod-pick" />\n'
    '            </intent-filter>\n'
    '        </activity>\n'
    '        <receiver android:name="org.ctod.ctod.ReminderReceiver"\n'
    '                  android:exported="false" />\n'
    '        <service android:name="org.ctod.ctod.ReminderRingService"\n'
    '                 android:foregroundServiceType="mediaPlayback"\n'
    '                 android:exported="false" />\n'
)
# Drop the components of an earlier run (or run again); the manifest may be regenerated.
existing = re.compile(
    r'\s*<activity android:name="org\.ctod\.ctod\.ReminderAlarmActivity".*?</activity>'
    r'|\s*<activity android:name="org\.ctod\.ctod\.MapLinkActivity".*?</activity>'
    r'|\s*<activity android:name="org\.ctod\.ctod\.ImagePickActivity".*?</activity>'
    r'|\s*<receiver android:name="org\.ctod\.ctod\.ReminderReceiver".*?/>'
    r'|\s*<service android:name="org\.ctod\.ctod\.ReminderRingService".*?/>',
    re.S)
root = Path(sys.argv[1])
changed = False
# The keyboard resizes the window instead of shifting it up (adjustPan would move the page header
# under the status bar when a field near the bottom gets the focus).
activity = re.compile(r'<activity[^>]*android:name="org\.ctod\.ctod\.CtodActivity"[^>]*>')
# The app logs in to a CToD server by IP and port, usually over plain HTTP on the local network;
# Android blocks cleartext traffic unless the application allows it.
application = re.compile(r"<application\b[^>]*>")


def fix_activity(match):
    tag = match.group(0)
    if "windowSoftInputMode" in tag:
        return tag
    if tag.rstrip().endswith("/>"):
        return tag.rstrip()[:-2].rstrip() + ' android:windowSoftInputMode="adjustResize" />'
    return tag.rstrip()[:-1].rstrip() + ' android:windowSoftInputMode="adjustResize">'


def fix_application(match):
    tag = match.group(0)
    if "usesCleartextTraffic" in tag:
        return tag
    if tag.rstrip().endswith("/>"):
        return tag.rstrip()[:-2].rstrip() + ' android:usesCleartextTraffic="true" />'
    return tag.rstrip()[:-1].rstrip() + ' android:usesCleartextTraffic="true">'


for name in ("AndroidManifest.xml", "src/main/AndroidManifest.xml"):
    path = root / name
    original = path.read_text(encoding="utf-8")
    text = existing.sub("", original)
    text = activity.sub(fix_activity, text)
    text = application.sub(fix_application, text, count=1)
    if components not in text:
        index = text.rfind("</application>")
        if index < 0:
            sys.exit(f"no </application> in {path}")
        text = text[:index] + components + text[index:]
    if text != original:
        path.write_text(text, encoding="utf-8")
        changed = True
print("changed" if changed else "unchanged")
EOF
)" || die "cannot patch the Android manifest"
    if [[ "$changed" != changed ]]; then
        return
    fi

    echo "==> Patching the manifest (reminder components, keyboard resize), repackaging"
    local task=assembleDebug ext=apk
    if [[ "$ANDROID_MODE" == release ]]; then
        task=bundleRelease ext=aab
    fi
    if ! ( cd "$dist" && ./gradlew --offline -q "$task" ); then
        ( cd "$dist" && ./gradlew -q "$task" ) ||
            die "gradle failed while adding the reminder receiver"
    fi
    local built target
    built="$(ls -t "$dist"/build/outputs/*/*/*."$ext" 2>/dev/null | head -1)"
    if [[ -z "$built" ]]; then
        die "gradle did not produce a .$ext file"
    fi
    for target in ./*."$ext"; do
        [[ -f "$target" ]] || continue
        cp "$built" "$target"
    done
}

build_android_apk() {
    "$PYTHON" -m buildozer android "$ANDROID_MODE"
}

# The build usually runs inside WSL/Linux, where the phone is not visible over USB: the device
# belongs to Windows. adb.exe from the Windows SDK works from WSL through the interop layer, so it
# is used when no native adb is on PATH (WSL usually sets appendWindowsPath = false, so the Windows
# PATH is asked through cmd.exe instead).
find_adb() {
    local candidate
    if [[ -n "${ADB:-}" ]]; then
        if command -v "$ADB" >/dev/null 2>&1 || [[ -x "$ADB" ]]; then
            printf '%s\n' "$ADB"
            return 0
        fi
        echo "ADB=$ADB is not an executable adb." >&2
        return 1
    fi
    for candidate in adb adb.exe; do
        if command -v "$candidate" >/dev/null 2>&1; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    for candidate in \
        "${ANDROID_HOME:-/nonexistent}/platform-tools/adb" \
        "${ANDROID_SDK_ROOT:-/nonexistent}/platform-tools/adb" \
        "${ANDROID_HOME:-/nonexistent}/platform-tools/adb.exe" \
        "${ANDROID_SDK_ROOT:-/nonexistent}/platform-tools/adb.exe" \
        "$HOME/Android/Sdk/platform-tools/adb" \
        /mnt/[a-z]/platform-tools/adb.exe \
        /mnt/[a-z]/AndroidTools/platform-tools/adb.exe \
        /mnt/[a-z]/Android/Sdk/platform-tools/adb.exe \
        /mnt/[a-z]/android-sdk/platform-tools/adb.exe; do
        if [[ -x "$candidate" ]]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    if command -v cmd.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
        for candidate in \
            "$(cmd.exe /c where adb.exe 2>/dev/null | tr -d '\r' | awk 'NF {print; exit}')" \
            "$(cmd.exe /c echo %LOCALAPPDATA%\\Android\\Sdk\\platform-tools\\adb.exe 2>/dev/null | tr -d '\r')"; do
            if [[ -n "$candidate" && "$candidate" == *:* ]]; then
                candidate="$(wslpath -u "$candidate" 2>/dev/null)"
                if [[ -n "$candidate" && -x "$candidate" ]]; then
                    printf '%s\n' "$candidate"
                    return 0
                fi
            fi
        done
    fi
    return 1
}

# adb.exe is a Windows program: it needs a Windows path for an APK that lives under /mnt/....
adb_path_arg() {
    local adb="$1" path="$2"
    if [[ "$adb" == *.exe ]] && command -v wslpath >/dev/null 2>&1; then
        wslpath -w "$path"
    else
        printf '%s\n' "$path"
    fi
}

install_android_apk() {
    local apk="$1" adb devices ready
    if ! adb="$(find_adb)"; then
        echo "--install: adb not found. Install the Android platform tools, add them to PATH, or set ADB=/path/to/adb." >&2
        exit 1
    fi
    echo "==> adb: $adb"
    devices="$("$adb" devices | tr -d '\r' | sed -n '2,$p' | awk 'NF >= 2 {print $1 " " $2}')"
    ready="$(printf '%s\n' "$devices" | awk '$2 == "device" {print $1; exit}')"
    if [[ -z "$ready" ]]; then
        echo "--install: no device is ready for installation. 'adb devices' reports:" >&2
        printf '%s\n' "${devices:-<no device>}" | sed 's/^/    /' >&2
        echo "Connect the phone with USB debugging enabled and accept the authorization prompt." >&2
        exit 1
    fi
    echo "==> Installing $(basename "$apk") on $ready"
    if ! "$adb" -s "$ready" install -r "$(adb_path_arg "$adb" "$apk")"; then
        echo "--install: adb install failed (see the message above)." >&2
        exit 1
    fi
    echo "==> Installed on $ready"
}

deploy_android() {
    case "$(uname -s)" in
        Linux|Darwin) ;;
        *)
            echo "pyside6-android-deploy only runs on Linux or macOS." >&2
            echo "On Windows, run ./deploy.sh android from Git Bash / MSYS2 (it hands the build to WSL2)." >&2
            exit 1
            ;;
    esac

    case "$ARCH" in
        aarch64|arm64-v8a) ARCH=aarch64 ;;
        x86_64) ;;
        *) die "Unsupported arch '$ARCH' (use aarch64 or x86_64)" ;;
    esac

    if [[ "$INSTALL_APK" -eq 1 && "$ANDROID_MODE" == release ]]; then
        die "--install needs a debug .apk; a release build produces a .aab that adb cannot install"
    fi

    # pytest needs a display stack that WSL does not have (PySide6 fails on libxkbcommon), so a
    # delegated build leaves the tests to Windows instead of failing before the build.
    if [[ "$DELEGATED_TO_WSL" -eq 1 && "$SKIP_TESTS_SET" -eq 0 ]]; then
        echo "==> Skipping tests in the WSL build; run 'python -m pytest' on Windows for those"
        SKIP_TESTS=1
    fi

    # Wheels downloaded with `qtpip download` sit in ~/wheels; use the newest matching ones so a
    # build (also one handed over from Windows) does not need them passed in.
    if [[ -z "$WHEEL_PYSIDE" ]]; then
        WHEEL_PYSIDE="$(ls -t "$HOME"/wheels/*pyside6*android*"$ARCH"*.whl 2>/dev/null | awk 'NR == 1' || true)"
    fi
    if [[ -z "$WHEEL_SHIBOKEN" ]]; then
        WHEEL_SHIBOKEN="$(ls -t "$HOME"/wheels/*shiboken6*android*"$ARCH"*.whl 2>/dev/null | awk 'NR == 1' || true)"
    fi

    if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))'; then
        echo "Python 3.10 or newer is required (found $("$PYTHON" --version 2>&1))." >&2
        exit 1
    fi

    DEPLOY="$(find_tool pyside6-android-deploy)"
    LRELEASE="$(find_tool pyside6-lrelease)"
    RCC="$(find_tool pyside6-rcc)"

    if [[ -z "$WHEEL_PYSIDE" || -z "$WHEEL_SHIBOKEN" ]]; then
        echo "Android wheels are required." >&2
        echo "Set WHEEL_PYSIDE and WHEEL_SHIBOKEN, or pass --wheel-pyside/--wheel-shiboken." >&2
        echo "Download them with: qtpip download PySide6 --android --arch $ARCH" >&2
        exit 2
    fi
    local wheel
    for wheel in "$WHEEL_PYSIDE" "$WHEEL_SHIBOKEN"; do
        if [[ ! -f "$wheel" ]]; then
            echo "Wheel not found: $wheel" >&2
            exit 2
        fi
    done

    echo "Python:                 $PYTHON"
    echo "pyside6-android-deploy: $DEPLOY"
    echo "Mode:                   $ANDROID_MODE"
    echo "Arch:                   $ARCH"
    echo "PySide6 wheel:          $WHEEL_PYSIDE"
    echo "shiboken6 wheel:        $WHEEL_SHIBOKEN"
    echo "Version:                $VERSION"
    if [[ "$INSTALL_APK" -eq 1 ]]; then
        echo "Install:                yes (adb install -r after the build)"
    fi

    compile_translations
    run_tests

    echo "==> Cleaning"
    find . -name __pycache__ -type d -prune -exec rm -rf {} +
    rm -rf .pytest_cache deployment
    # pyside6-android-deploy writes buildozer.spec on every run; a stale one makes it
    # reuse old paths, permissions and icon, so always regenerate it.
    rm -f buildozer.spec ./*.apk ./*.aab

    backup_spec
    # The tool writes wheel/SDK/NDK paths into the spec; keep those local to this run.
    # Buildozer needs a raster icon rather than the Windows .ico used by the desktop build.
    sed -i.bak -E \
        -e "/^\[buildozer\]/,/^\[/ s|^mode = .*|mode = $ANDROID_MODE|" \
        -e "/^\[buildozer\]/,/^\[/ s|^arch = .*|arch = $ARCH|" \
        -e "s|^icon = .*|icon = res/android/icon.png|" \
        "$SPEC"
    rm -f "$SPEC.bak"

    # pyside6-android-deploy has no positional entry point: it requires ./main.py in the
    # project directory (unlike pyside6-deploy). --init writes buildozer.spec and the p4a
    # recipes without building, so the spec can be adjusted before buildozer runs.
    local init_args=(-c "$SPEC" -f --init --keep-deployment-files)
    init_args+=("--wheel-pyside=$WHEEL_PYSIDE" "--wheel-shiboken=$WHEEL_SHIBOKEN")

    echo "==> Generating buildozer.spec"
    BUILD_DIR="${CTOD_ANDROID_BUILD_DIR:-$HOME/.ctod-android-build}"
    export CTOD_ANDROID_BUILD_DIR="$BUILD_DIR"
    "$DEPLOY" "${init_args[@]}"
    if [[ ! -f buildozer.spec ]]; then
        echo "Deployment failed: pyside6-android-deploy did not create buildozer.spec" >&2
        exit 1
    fi
    patch_buildozer_spec

    if [[ "$DRY_RUN" -eq 1 ]]; then
        echo "==> Would build $APP_NAME $VERSION ($ANDROID_MODE, $ARCH) with:"
        echo "    $PYTHON -m buildozer android $ANDROID_MODE"
        exit 0
    fi

    echo "==> Building $APP_NAME $VERSION ($ANDROID_MODE, $ARCH)"
    # p4a reuses the generated recipes and the cached build, so this is the only build.
    build_android_apk
    add_reminder_receiver

    local artifacts expected
    shopt -s nullglob
    if [[ "$ANDROID_MODE" == release ]]; then
        artifacts=(./*.aab)
        expected=".aab"
    else
        artifacts=(./*.apk)
        expected=".apk"
    fi
    shopt -u nullglob
    if [[ ${#artifacts[@]} -eq 0 ]]; then
        echo "Build failed: no $expected produced in $(pwd)" >&2
        exit 1
    fi
    if [[ "$KEEP_DEPLOYMENT" -eq 0 ]]; then
        # Both are regenerated on the next run; keep them only when debugging the build.
        rm -rf buildozer.spec deployment
    fi
    if [[ "$INSTALL_APK" -eq 1 ]]; then
        install_android_apk "${artifacts[0]}"
    fi
    echo "==> Done:"
    printf '    %s\n' "${artifacts[@]}"
}

# pyside6-ios-deploy copies every .py file under the project directory into the app bundle,
# so the pure-Python rubicon-objc package has to sit next to the sources during Xcode builds.
ensure_rubicon() {
    if [[ -d rubicon/objc ]]; then
        return
    fi
    echo "==> Fetching rubicon-objc (iOS notifications)"
    local tmp
    tmp="$(mktemp -d)"
    if ! "$PYTHON" -m pip download rubicon-objc --no-deps --only-binary=:all: --quiet -d "$tmp"; then
        echo "warning: could not download rubicon-objc; the app will run without reminders on iOS." >&2
        rm -rf "$tmp"
        return
    fi
    if ! "$PYTHON" - "$tmp" <<'EOF'
import glob
import sys
import zipfile

wheel = glob.glob(sys.argv[1] + "/rubicon_objc-*.whl")[0]
with zipfile.ZipFile(wheel) as archive:
    for name in archive.namelist():
        if name.startswith("rubicon/"):
            archive.extract(name, ".")
EOF
    then
        echo "warning: could not unpack rubicon-objc; the app will run without reminders on iOS." >&2
    fi
    rm -rf "$tmp"
}

deploy_ios() {
    case "$(uname -s)" in
        Darwin) ;;
        *)
            echo "pyside6-ios-deploy only runs on macOS (it generates an Xcode project)." >&2
            exit 1
            ;;
    esac

    DEPLOY="$(find_tool pyside6-ios-deploy)"
    LRELEASE="$(find_tool pyside6-lrelease)"
    RCC="$(find_tool pyside6-rcc)"

    if [[ -z "$WHEEL_PYSIDE" || -z "$WHEEL_SHIBOKEN" ]]; then
        echo "iOS wheels are required." >&2
        echo "Set WHEEL_PYSIDE and WHEEL_SHIBOKEN, or pass --wheel-pyside/--wheel-shiboken." >&2
        echo "Download them with: qtpip download PySide6 --ios --arch arm64 --platform device" >&2
        exit 2
    fi
    local wheel
    for wheel in "$WHEEL_PYSIDE" "$WHEEL_SHIBOKEN"; do
        if [[ ! -f "$wheel" ]]; then
            echo "Wheel not found: $wheel" >&2
            exit 2
        fi
    done

    echo "Python:             $PYTHON"
    echo "pyside6-ios-deploy: $DEPLOY"
    echo "PySide6 wheel:      $WHEEL_PYSIDE"
    echo "shiboken6 wheel:    $WHEEL_SHIBOKEN"
    echo "Version:            $VERSION"
    echo "Team ID:            ${TEAM_ID:-<none: simulator builds only>}"

    compile_translations
    run_tests

    echo "==> Cleaning"
    find . -name __pycache__ -type d -prune -exec rm -rf {} +
    # deployment/ keeps the generated project and the unpacked wheel cache; the tool refreshes it.
    rm -rf .pytest_cache
    if [[ "$RUBICON" -eq 1 ]]; then
        ensure_rubicon
    fi

    backup_spec
    local args=(main.py -c "$SPEC" --name "$APP_NAME" "--app-version=$VERSION"
        "--wheel-pyside=$WHEEL_PYSIDE" "--wheel-shiboken=$WHEEL_SHIBOKEN")
    if [[ -n "$TEAM_ID" ]]; then
        args+=("--team-id=$TEAM_ID")
    fi
    if [[ -n "$BUNDLE_ID" ]]; then
        args+=("--bundle-id=$BUNDLE_ID")
    fi
    if [[ "$DRY_RUN" -eq 1 ]]; then
        args+=(--dry-run)
    fi

    echo "==> Generating the Xcode project"
    "$DEPLOY" "${args[@]}"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        exit 0
    fi

    local projects=()
    shopt -s nullglob
    projects=(deployment/*/"$APP_NAME.xcodeproj")
    shopt -u nullglob
    if [[ ${#projects[@]} -eq 0 ]]; then
        echo "Deployment failed: no $APP_NAME.xcodeproj in deployment/" >&2
        exit 1
    fi
    cat <<EOF
==> Done: $(pwd)/${projects[0]}

Build, sign and run it from Xcode:
    open "${projects[0]}"

pyside6-ios-deploy cannot do these steps, so repeat them after every run:
    1. Drag res/ios/Assets.xcassets into the project (Copy items if needed, app target).
    2. Target > General > App Icons and Launch Screen: App Icon = AppIcon.
    3. For reminders: add the Time Sensitive Notifications capability.
EOF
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
    android) deploy_android ;;
    ios) deploy_ios ;;
    web) deploy_web ;;
esac
