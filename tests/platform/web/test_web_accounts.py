import sqlite3
import time

import pytest

from ctod.platform.web.accounts import Accounts, LoginThrottle, validate_password, validate_username


@pytest.fixture
def accounts(tmp_path):
    instance = Accounts(tmp_path)
    yield instance
    instance.close()


def test_users_passwords_and_short_passwords(accounts):
    user = accounts.create_user("alice", "1")
    assert user["username"] == "alice"
    assert validate_password("1") == "1"
    with pytest.raises(ValueError):
        validate_password("")
    with pytest.raises(ValueError):
        accounts.create_user("bob", "")
    with pytest.raises(ValueError):
        accounts.create_user("alice", "other")
    with pytest.raises(ValueError):
        validate_username("has space")
    with pytest.raises(ValueError):
        validate_username("")
    assert accounts.authenticate("alice", "1")["id"] == user["id"]
    assert accounts.authenticate("ALICE", "1") is not None
    assert accounts.authenticate("alice", "wrong") is None
    assert accounts.authenticate("nobody", "1") is None
    assert [item["username"] for item in accounts.list_users()] == ["alice"]
    # The password is stored as a salted hash, not plain text.
    row = accounts._conn.execute(
        "SELECT password_hash, salt, iterations FROM users WHERE id = ?", (user["id"],)
    ).fetchone()
    assert row["password_hash"] != "1" and len(row["salt"]) == 32
    assert row["iterations"] == 200_000
    assert accounts.set_password("alice", "2") is True
    assert accounts.set_password("nobody", "2") is False
    assert accounts.authenticate("alice", "1") is None
    assert accounts.authenticate("alice", "2") is not None


def test_sessions_expiry_refresh_and_revocation(accounts):
    user = accounts.create_user("alice", "pw")
    token, expires = accounts.create_session(user["id"])
    assert expires > int(time.time())
    assert accounts.session_user(token)["username"] == "alice"
    assert accounts.session_user("bad") is None
    # last_seen_at is refreshed when it is older than 5 minutes.
    old = int(time.time()) - 1000
    accounts._conn.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?",
                           (old, accounts._conn.execute(
                               "SELECT token_hash FROM sessions").fetchone()["token_hash"]))
    accounts._conn.commit()
    assert accounts.session_user(token) is not None
    assert accounts._conn.execute(
        "SELECT last_seen_at FROM sessions").fetchone()["last_seen_at"] > old
    expired, _ = accounts.create_session(user["id"], ttl_seconds=-1)
    assert accounts.session_user(expired) is None
    accounts.revoke_session(token)
    assert accounts.session_user(token) is None
    first, _ = accounts.create_session(user["id"])
    second, _ = accounts.create_session(user["id"])
    accounts.revoke_user_sessions(user["id"], keep_token=first)
    assert accounts.session_user(first) is not None
    assert accounts.session_user(second) is None
    assert accounts.revoke_sessions_for("alice") is True
    assert accounts.session_user(first) is None
    assert accounts.revoke_sessions_for("nobody") is False
    stale, _ = accounts.create_session(user["id"], ttl_seconds=-1)
    accounts.cleanup_sessions()
    assert accounts._conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_login_throttle():
    throttle = LoginThrottle(limit=2, window_seconds=60)
    assert throttle.retry_after("1.2.3.4", "alice") == 0
    throttle.record_failure("1.2.3.4", "alice")
    assert throttle.retry_after("1.2.3.4", "alice") == 0
    throttle.record_failure("1.2.3.4", "ALICE")
    assert throttle.retry_after("1.2.3.4", "alice") > 0
    # Another address is not limited by the username check.
    assert throttle.retry_after("5.6.7.8", "alice") == 0
    throttle.reset("1.2.3.4", "alice")
    assert throttle.retry_after("1.2.3.4", "alice") == 0
    # Per-address limit applies to every username tried from the same address.
    throttle.record_failure("9.9.9.9", "one")
    throttle.record_failure("9.9.9.9", "two")
    assert throttle.retry_after("9.9.9.9", "three") > 0


def test_settings_defaults_and_updates(accounts):
    user = accounts.create_user("alice", "pw")
    settings = accounts.get_settings(user["id"])
    assert settings == {"calendarShown": True, "showCompleted": True,
                        "amapKey": "", "amapSecret": ""}
    assert "language" not in settings and "testMode" not in settings
    updated = accounts.update_settings(user["id"], {
        "calendarShown": False, "showCompleted": False,
        "amapKey": "  key ", "amapSecret": "secret", "language": "zh_CN",
    })
    assert updated == {"calendarShown": False, "showCompleted": False,
                       "amapKey": "key", "amapSecret": "secret"}
    with pytest.raises(ValueError):
        accounts.update_settings(user["id"], {"amapKey": 1})
    with pytest.raises(ValueError):
        accounts.update_settings(user["id"], [])


def test_old_accounts_db_with_language_column_still_works(tmp_path):
    accounts = Accounts(tmp_path)
    user = accounts.create_user("alice", "pw")
    accounts.close()
    connection = sqlite3.connect(str(tmp_path / "accounts.db"))
    connection.execute("ALTER TABLE user_settings ADD COLUMN language TEXT NOT NULL DEFAULT 'en'")
    connection.commit()
    connection.close()
    accounts = Accounts(tmp_path)
    try:
        assert accounts.get_settings(user["id"])["calendarShown"] is True
        assert accounts.update_settings(user["id"], {"showCompleted": False})["showCompleted"] is False
        bob = accounts.create_user("bob", "pw2")
        assert accounts.get_settings(bob["id"])["calendarShown"] is True
    finally:
        accounts.close()


def test_cli_user_add_and_passwd_accept_short_passwords(tmp_path, qapp, monkeypatch):
    from types import SimpleNamespace

    import web_server

    passwords = iter(["1", "2"])
    monkeypatch.setattr(web_server, "_prompt_password", lambda confirm=True: next(passwords))
    add_args = SimpleNamespace(data_dir=str(tmp_path), user_action="add", username="alice")
    assert web_server.user_command(add_args) == 0
    accounts = Accounts(tmp_path)
    try:
        assert accounts.authenticate("alice", "1") is not None
        token, _ = accounts.create_session(accounts.authenticate("alice", "1")["id"])
        accounts.close()
        accounts = Accounts(tmp_path)
        passwd_args = SimpleNamespace(data_dir=str(tmp_path), user_action="passwd", username="alice")
        assert web_server.user_command(passwd_args) == 0
        accounts.close()
        accounts = Accounts(tmp_path)
        assert accounts.authenticate("alice", "1") is None
        assert accounts.authenticate("alice", "2") is not None
        assert accounts.session_user(token) is None  # password change logs out old sessions
    finally:
        accounts.close()
    monkeypatch.setattr(web_server, "_prompt_password", lambda confirm=True: "x")
    try:
        web_server.user_command(SimpleNamespace(
            data_dir=str(tmp_path), user_action="passwd", username="nobody"))
    except SystemExit:
        pass
    else:
        raise AssertionError("changing a missing user's password should fail")
    monkeypatch.setattr(web_server, "_prompt_password", lambda confirm=True: "")
    try:
        web_server.user_command(SimpleNamespace(
            data_dir=str(tmp_path), user_action="add", username="bob"))
    except SystemExit:
        pass
    else:
        raise AssertionError("empty password should be rejected")
