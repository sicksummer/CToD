"""Minimal Chrome DevTools Protocol client over a standard-library WebSocket (no extra packages)."""

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import time
import urllib.parse
import urllib.request


class WebSocket:
    def __init__(self, url, timeout=20.0):
        parts = urllib.parse.urlsplit(url)
        host, port = parts.hostname, parts.port or 80
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode("ascii"))
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("websocket handshake failed")
            response += chunk
        header, rest = response.split(b"\r\n\r\n", 1)
        if b" 101 " not in header.split(b"\r\n", 1)[0]:
            raise RuntimeError("websocket handshake rejected: %r" % header[:200])
        expected = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest())
        if expected not in header:
            raise RuntimeError("websocket handshake key mismatch")
        self.buffer = rest

    def close(self):
        try:
            self._send_frame(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass

    def _read_exact(self, count):
        while len(self.buffer) < count:
            chunk = self.sock.recv(max(4096, count - len(self.buffer)))
            if not chunk:
                raise EOFError("websocket closed")
            self.buffer += chunk
        data, self.buffer = self.buffer[:count], self.buffer[count:]
        return data

    def _send_frame(self, opcode, data):
        mask = os.urandom(4)
        header = bytes([0x80 | opcode])
        length = len(data)
        if length < 126:
            header += bytes([0x80 | length])
        elif length < 65536:
            header += bytes([0x80 | 126]) + struct.pack(">H", length)
        else:
            header += bytes([0x80 | 127]) + struct.pack(">Q", length)
        payload = bytes(byte ^ mask[i % 4] for i, byte in enumerate(data))
        self.sock.sendall(header + mask + payload)

    def send_text(self, text):
        self._send_frame(0x1, text.encode("utf-8"))

    def recv_text(self):
        message = b""
        while True:
            first, second = self._read_exact(2)
            fin = bool(first & 0x80)
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            payload = self._read_exact(length) if length else b""
            if mask:
                payload = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                raise EOFError("websocket closed by peer")
            if opcode in (0x0, 0x1, 0x2):
                message += payload
                if fin:
                    return message.decode("utf-8")


def find_browser():
    candidates = [
        os.environ.get("EDGE_PATH", ""),
        os.environ.get("CHROME_PATH", ""),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        shutil.which("msedge") or "",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    raise RuntimeError("Microsoft Edge or Google Chrome was not found")


class CDP:
    def __init__(self, port=9223, profile="", width=420, height=760):
        browser = find_browser()
        self.proc = subprocess.Popen([
            browser, "--headless=new", "--disable-gpu", "--no-first-run",
            "--remote-debugging-port=" + str(port), "--remote-allow-origins=*",
            "--user-data-dir=" + str(profile or os.path.join(os.getcwd(), "edge-cdp")),
            "--window-size=%d,%d" % (width, height), "--hide-scrollbars", "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws_url = None
        for _ in range(80):
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/json/list" % port, timeout=1) as reply:
                    targets = json.loads(reply.read().decode("utf-8"))
                pages = [target for target in targets if target.get("type") == "page"]
                if pages:
                    ws_url = pages[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            time.sleep(0.2)
        if not ws_url:
            self.close()
            raise RuntimeError("no browser DevTools target")
        self.ws = WebSocket(ws_url)
        self.seq = 0
        self.events = []
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("Log.enable")

    def close(self):
        try:
            if getattr(self, "ws", None):
                self.ws.close()
        except Exception:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass

    def send(self, method, params=None):
        self.seq += 1
        current = self.seq
        self.ws.send_text(json.dumps({"id": current, "method": method, "params": params or {}}))
        while True:
            raw = self.ws.recv_text()
            if not raw:
                continue
            message = json.loads(raw)
            if message.get("id") == current:
                if "error" in message:
                    raise RuntimeError("%s: %s" % (method, message["error"]))
                return message.get("result", {})
            self.events.append(message)

    def eval(self, expression, await_promise=True):
        result = self.send("Runtime.evaluate", {
            "expression": expression, "awaitPromise": await_promise,
            "returnByValue": True, "userGesture": True,
        })
        if "exceptionDetails" in result:
            raise RuntimeError("JS error: " + json.dumps(result["exceptionDetails"])[:800])
        value = result.get("result", {})
        if value.get("subtype") == "error":
            raise RuntimeError("JS error: " + str(value.get("description")))
        return value.get("value")

    def wait_for(self, expression, timeout=10.0, interval=0.15):
        end = time.time() + timeout
        last = None
        while time.time() < end:
            try:
                value = self.eval(expression, await_promise=False)
                if value:
                    return value
                last = value
            except Exception as exc:
                last = str(exc)
            time.sleep(interval)
        raise RuntimeError("timeout waiting for %s (last=%r)" % (expression, last))

    def navigate(self, url):
        self.send("Page.navigate", {"url": url})
        time.sleep(0.4)

    def screenshot(self, path):
        data = self.send("Page.captureScreenshot", {"format": "png"})
        with open(path, "wb") as handle:
            handle.write(base64.b64decode(data["data"]))

    def set_viewport(self, width, height, mobile=False, scale=1):
        self.send("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": scale, "mobile": mobile,
        })

    def logs(self):
        lines = []
        for message in self.events:
            method = message.get("method")
            params = message.get("params", {})
            if method == "Runtime.exceptionThrown":
                details = params.get("exceptionDetails", {})
                lines.append("EXCEPTION: %s %s" % (
                    details.get("text"), details.get("exception", {}).get("description", "")))
            elif method == "Log.entryAdded":
                entry = params.get("entry", {})
                if entry.get("level") == "error":
                    lines.append("LOG error: %s" % entry.get("text"))
        return lines
