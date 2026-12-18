import json
from pathlib import Path

import pytest

from ctod.platform.web.accounts import Accounts
from ctod.platform.web.api import Request, WebApp
from ctod.platform.web.contexts import ContextManager
from ctod.platform.web.translations import load_translations

PROJECT_DIR = Path(__file__).resolve().parents[3]


@pytest.fixture
def web(qapp, tmp_path):
    data_dir = tmp_path / "server"
    accounts = Accounts(data_dir)
    contexts = ContextManager(accounts, data_dir)
    translations = load_translations(PROJECT_DIR / "web", PROJECT_DIR / "i18n" / "ctod_zh_CN.ts")
    app = WebApp(data_dir, PROJECT_DIR / "web", PROJECT_DIR, accounts, contexts, translations)
    yield app, accounts, contexts, tmp_path
    contexts.close_all()
    accounts.close()


class Api:
    def __init__(self, app):
        self.app = app

    def call(self, method, path, body=None, token=None, cookie=None, headers=None, query=None,
             raw=None, content_type=None, address="127.0.0.1", host="localhost"):
        headers = dict(headers or {})
        if method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
            headers.setdefault("X-Requested-With", "CToD")
        if token:
            headers["Authorization"] = "Bearer " + token
        if cookie:
            headers["Cookie"] = "ctod_session=" + cookie
        if raw is not None:
            data = raw
            headers.setdefault("Content-Type", content_type or "application/octet-stream")
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        else:
            data = b""
        request = Request(method.upper(), path, query or {},
                          {key.lower(): value for key, value in headers.items()},
                          data, address, host)
        return self.app.dispatch(request)

    @staticmethod
    def data(response):
        return json.loads(response.body.decode("utf-8"))

    def login(self, accounts, username, password):
        accounts.create_user(username, password)
        response = self.call("POST", "/api/v1/auth/token",
                             body={"username": username, "password": password})
        assert response.status == 200
        return self.data(response)["token"]


@pytest.fixture
def api(web):
    return Api(web[0])
