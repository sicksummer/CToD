"""HTTP server entry point for the CToD web version."""

import logging
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, unquote, urlsplit

from PySide6.QtCore import QCoreApplication

from .accounts import Accounts
from .api import Request, WebApp, error_response
from .contexts import ContextManager
from .translations import load_translations

log = logging.getLogger(__name__)

MAX_BODY_BYTES = 300 * 1024 * 1024
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob: https://*.autonavi.com "
        "http://*.autonavi.com; style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
}


class RequestHandler(BaseHTTPRequestHandler):
    web_app: Optional[WebApp] = None
    server_version = "CToD"
    protocol_version = "HTTP/1.0"

    def version_string(self) -> str:
        return self.server_version

    def log_message(self, fmt, *args) -> None:
        log.info("%s - %s", self.address_string(), fmt % args)

    def _write(self, response) -> None:
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(response.body)))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        for name, value in response.headers.items():
            self.send_header(name, value)
        for cookie in response.cookies:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if self.command != "HEAD" and response.body:
            try:
                self.wfile.write(response.body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _handle(self) -> None:
        try:
            content_length = self.headers.get("Content-Length")
            if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                self._write(error_response(411, "length_required", "use Content-Length"))
                return
            try:
                length = int(content_length or "0")
            except ValueError:
                self._write(error_response(400, "bad_request", "invalid Content-Length"))
                return
            if length < 0:
                self._write(error_response(400, "bad_request", "invalid Content-Length"))
                return
            if length > MAX_BODY_BYTES:
                self._write(error_response(413, "too_large", "request body is too large"))
                return
            body = self.rfile.read(length) if length else b""
            parts = urlsplit(self.path)
            query = {key: values[-1] for key, values in
                     parse_qs(parts.query, keep_blank_values=True).items()}
            headers = {key.lower(): value for key, value in self.headers.items()}
            request = Request(
                self.command,
                unquote(parts.path),
                query,
                headers,
                body,
                self.client_address[0] if self.client_address else "",
                host=headers.get("host", ""),
            )
            response = self.web_app.dispatch(request)
            self._write(response)
        except Exception:
            log.exception("unhandled error")
            try:
                self._write(error_response(500, "internal_error", "internal server error"))
            except Exception:
                pass

    def do_GET(self) -> None:
        self._handle()

    def do_HEAD(self) -> None:
        self._handle()

    def do_POST(self) -> None:
        self._handle()

    def do_PUT(self) -> None:
        self._handle()

    def do_PATCH(self) -> None:
        self._handle()

    def do_DELETE(self) -> None:
        self._handle()

    def do_OPTIONS(self) -> None:
        self._write(error_response(405, "method_not_allowed"))


class WebHTTPServer(HTTPServer):
    allow_reuse_address = True
    request_queue_size = 64


def create_app(data_dir: Path, web_dir: Path, project_dir: Path,
               behind_proxy: bool = False, secure_cookies: bool = False):
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    accounts = Accounts(data_dir)
    accounts.cleanup_sessions()
    contexts = ContextManager(accounts, data_dir)
    translations = load_translations(Path(web_dir), Path(project_dir) / "i18n" / "ctod_zh_CN.ts")
    app = WebApp(data_dir, Path(web_dir), Path(project_dir), accounts, contexts, translations,
                 behind_proxy=behind_proxy, secure_cookies=secure_cookies)
    return app


def run_server(host: str, port: int, data_dir: Path, web_dir: Path, project_dir: Path,
               behind_proxy: bool = False, secure_cookies: bool = False) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    app = create_app(data_dir, web_dir, project_dir, behind_proxy, secure_cookies)
    handler = type("CtodRequestHandler", (RequestHandler,), {"web_app": app})
    server = WebHTTPServer((host, port), handler)
    actual_host, actual_port = server.server_address[:2]
    print("CToD web server listening on http://%s:%s" % (actual_host, actual_port), flush=True)
    print("Data directory: %s" % data_dir, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping server.", flush=True)
    finally:
        server.server_close()
        app.contexts.close_all()
        app.accounts.close()
    return 0
