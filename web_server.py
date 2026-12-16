"""CToD web server: serves the browser UI and a multi-user JSON API.

Usage:
    python web_server.py [--host 127.0.0.1] [--port 8080] [--data-dir PATH]
                         [--behind-proxy] [--secure-cookies]
    python web_server.py user add <username>
    python web_server.py user passwd <username>
    python web_server.py user list
"""

import argparse
import getpass
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QStandardPaths

from ctod.platform.web.accounts import Accounts

APP_DIR = Path(__file__).resolve().parent
WEB_DIR = APP_DIR / "web"


def default_data_dir() -> Path:
    QCoreApplication.setOrganizationName("CToD")
    QCoreApplication.setApplicationName("CToD")
    return Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)) / "server"


def _app() -> QCoreApplication:
    QCoreApplication.setOrganizationName("CToD")
    QCoreApplication.setApplicationName("CToD")
    return QCoreApplication.instance() or QCoreApplication([])


def _prompt_password(confirm: bool = True) -> str:
    password = getpass.getpass("Password: ")
    if confirm:
        again = getpass.getpass("Repeat password: ")
        if password != again:
            raise SystemExit("Passwords do not match.")
    return password


def user_command(args) -> int:
    _app()
    data_dir = Path(args.data_dir).expanduser() if args.data_dir else default_data_dir()
    accounts = Accounts(data_dir)
    try:
        if args.user_action == "add":
            password = _prompt_password()
            try:
                user = accounts.create_user(args.username, password)
            except ValueError as exc:
                raise SystemExit("Cannot create user: %s" % exc)
            print("Created user %s (id %s)." % (user["username"], user["id"]))
        elif args.user_action == "passwd":
            password = _prompt_password()
            try:
                ok = accounts.set_password(args.username, password)
            except ValueError as exc:
                raise SystemExit("Cannot change password: %s" % exc)
            if not ok:
                raise SystemExit("No such user: %s" % args.username)
            accounts.revoke_sessions_for(args.username)
            print("Password changed for %s." % args.username)
        elif args.user_action == "list":
            for user in accounts.list_users():
                print("%s\t%s\t%s" % (user["id"], user["username"], user["createdAt"]))
    finally:
        accounts.close()
    return 0


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="web_server.py", description="CToD web server")
    parser.add_argument("--host", default="127.0.0.1", help="listen address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8080, help="listen port (default 8080)")
    parser.add_argument("--data-dir", default="", help="data folder (default: app data/server)")
    parser.add_argument("--behind-proxy", action="store_true",
                        help="trust X-Forwarded-For / X-Forwarded-Proto from a reverse proxy")
    parser.add_argument("--secure-cookies", action="store_true",
                        help="always mark session cookies Secure (HTTPS required)")
    sub = parser.add_subparsers(dest="command")
    user = sub.add_parser("user", help="manage user accounts")
    user_sub = user.add_subparsers(dest="user_action", required=True)
    add = user_sub.add_parser("add", help="create an account")
    add.add_argument("username")
    passwd = user_sub.add_parser("passwd", help="change an account's password")
    passwd.add_argument("username")
    user_sub.add_parser("list", help="list accounts")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.command == "user":
        return user_command(args)
    _app()
    data_dir = Path(args.data_dir).expanduser() if args.data_dir else default_data_dir()
    from ctod.platform.web.server import run_server
    return run_server(args.host, args.port, data_dir, WEB_DIR, APP_DIR,
                      behind_proxy=args.behind_proxy, secure_cookies=args.secure_cookies)


if __name__ == "__main__":
    sys.exit(main())
