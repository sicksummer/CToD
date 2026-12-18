"""User accounts, password hashing, sessions and per-user settings for the web server."""

import hashlib
import hmac
import math
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ctod.common.patterns import dedupe_patterns, normalize_patterns

PBKDF2_ITERATIONS = 200_000
SESSION_TTL_SECONDS = 30 * 24 * 3600
_DUMMY_SALT = b"\0" * 16


def validate_username(username: str) -> str:
    username = (username or "").strip()
    if not 1 <= len(username) <= 32:
        raise ValueError("username must be 1 to 32 characters")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in username):
        raise ValueError("username must not contain spaces or control characters")
    return username


def validate_password(password: str) -> str:
    if not password:
        raise ValueError("password must not be empty")
    return password


def _hash_password(password: str, salt: bytes, iterations: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LoginThrottle:
    """Limits repeated failed logins per client address and username (in memory)."""

    def __init__(self, limit: int = 10, window_seconds: int = 300):
        self._limit = limit
        self._window = window_seconds
        self._failures: Dict[str, List[float]] = {}
        self._lock = threading.Lock()

    def _keys(self, address: str, username: str) -> Tuple[str, str]:
        return "ip:" + address, "user:" + address + "|" + username.strip().lower()

    def _recent(self, key: str, now: float) -> List[float]:
        items = [stamp for stamp in self._failures.get(key, []) if now - stamp < self._window]
        if items:
            self._failures[key] = items
        else:
            self._failures.pop(key, None)
        return items

    def retry_after(self, address: str, username: str) -> int:
        now = time.time()
        with self._lock:
            wait = 0
            for key in self._keys(address, username):
                items = self._recent(key, now)
                if len(items) >= self._limit:
                    wait = max(wait, int(math.ceil(items[0] + self._window - now)))
            return max(0, wait)

    def record_failure(self, address: str, username: str) -> None:
        now = time.time()
        with self._lock:
            for key in self._keys(address, username):
                items = self._recent(key, now)
                items.append(now)
                self._failures[key] = items

    def reset(self, address: str, username: str) -> None:
        with self._lock:
            for key in self._keys(address, username):
                self._failures.pop(key, None)


class Accounts:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "accounts.db"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                iterations INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                calendar_shown INTEGER NOT NULL DEFAULT 1,
                show_completed INTEGER NOT NULL DEFAULT 1,
                amap_key TEXT NOT NULL DEFAULT '',
                amap_secret TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS note_patterns (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                text TEXT NOT NULL,
                PRIMARY KEY (user_id, position)
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _public_user(row: sqlite3.Row) -> Dict:
        return {"id": row["id"], "username": row["username"],
                "createdAt": row["created_at"]}

    def create_user(self, username: str, password: str) -> Dict:
        username = validate_username(username)
        validate_password(password)
        salt = secrets.token_bytes(16)
        password_hash = _hash_password(password, salt, PBKDF2_ITERATIONS)
        with self._lock:
            try:
                cursor = self._conn.execute(
                    "INSERT INTO users (username, password_hash, salt, iterations, created_at)"
                    " VALUES (?, ?, ?, ?, datetime('now', 'localtime'))",
                    (username, password_hash, salt.hex(), PBKDF2_ITERATIONS),
                )
                user_id = cursor.lastrowid
                self._conn.execute("INSERT OR IGNORE INTO user_settings (user_id) VALUES (?)",
                                   (user_id,))
                self._conn.commit()
            except sqlite3.IntegrityError:
                raise ValueError("username already exists")
            row = self._conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._public_user(row)

    def set_password(self, username: str, password: str) -> bool:
        username = validate_username(username)
        validate_password(password)
        salt = secrets.token_bytes(16)
        password_hash = _hash_password(password, salt, PBKDF2_ITERATIONS)
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE users SET password_hash = ?, salt = ?, iterations = ? WHERE username = ?",
                (password_hash, salt.hex(), PBKDF2_ITERATIONS, username),
            )
            self._conn.commit()
        return cursor.rowcount > 0

    def list_users(self) -> List[Dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, username, created_at FROM users ORDER BY username COLLATE NOCASE"
            ).fetchall()
        return [self._public_user(row) for row in rows]

    def get_user(self, user_id: int) -> Optional[Dict]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._public_user(row) if row else None

    def _get_password_row(self, username: str) -> Optional[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM users WHERE username = ?", (username.strip(),)
            ).fetchone()

    def authenticate(self, username: str, password: str) -> Optional[Dict]:
        row = self._get_password_row(username)
        if row is None:
            _hash_password(password or "", _DUMMY_SALT, PBKDF2_ITERATIONS)
            return None
        salt = bytes.fromhex(row["salt"])
        candidate = _hash_password(password or "", salt, int(row["iterations"]))
        if not hmac.compare_digest(candidate, row["password_hash"]):
            return None
        return self._public_user(row)

    def create_session(self, user_id: int, ttl_seconds: int = SESSION_TTL_SECONDS) -> Tuple[str, int]:
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        expires = now + ttl_seconds
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, last_seen_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (_token_hash(token), user_id, now, expires, now),
            )
            self._conn.commit()
        return token, expires

    def session_user(self, token: str) -> Optional[Dict]:
        if not token:
            return None
        now = int(time.time())
        token_hash = _token_hash(token)
        with self._lock:
            row = self._conn.execute(
                "SELECT s.expires_at, s.last_seen_at, u.* FROM sessions s"
                " JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] <= now:
                self._conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
                self._conn.commit()
                return None
            if now - int(row["last_seen_at"]) >= 300:
                self._conn.execute(
                    "UPDATE sessions SET last_seen_at = ?, expires_at = ? WHERE token_hash = ?",
                    (now, now + SESSION_TTL_SECONDS, token_hash),
                )
                self._conn.commit()
            return self._public_user(row)

    def revoke_session(self, token: str) -> None:
        if not token:
            return
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
            self._conn.commit()

    def revoke_user_sessions(self, user_id: int, keep_token: Optional[str] = None) -> None:
        with self._lock:
            if keep_token:
                self._conn.execute(
                    "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                    (user_id, _token_hash(keep_token)),
                )
            else:
                self._conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            self._conn.commit()

    def revoke_sessions_for(self, username: str) -> bool:
        row = self._get_password_row(username)
        if row is None:
            return False
        self.revoke_user_sessions(int(row["id"]))
        return True

    def cleanup_sessions(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
            self._conn.commit()

    def get_settings(self, user_id: int) -> Dict:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM user_settings WHERE user_id = ?", (user_id,)
            ).fetchone()
            if row is None:
                self._conn.execute("INSERT OR IGNORE INTO user_settings (user_id) VALUES (?)",
                                   (user_id,))
                self._conn.commit()
                row = self._conn.execute(
                    "SELECT * FROM user_settings WHERE user_id = ?", (user_id,)
                ).fetchone()
        return self._settings_dict(row)

    @staticmethod
    def _settings_dict(row: sqlite3.Row) -> Dict:
        return {
            "calendarShown": bool(row["calendar_shown"]),
            "showCompleted": bool(row["show_completed"]),
            "amapKey": row["amap_key"] or "",
            "amapSecret": row["amap_secret"] or "",
        }

    def update_settings(self, user_id: int, data: Dict) -> Dict:
        if not isinstance(data, dict):
            raise ValueError("settings must be an object")
        updates = {}
        if "calendarShown" in data:
            updates["calendar_shown"] = 1 if bool(data["calendarShown"]) else 0
        if "showCompleted" in data:
            updates["show_completed"] = 1 if bool(data["showCompleted"]) else 0
        if "amapKey" in data:
            if not isinstance(data["amapKey"], str):
                raise ValueError("amapKey must be a string")
            updates["amap_key"] = data["amapKey"].strip()
        if "amapSecret" in data:
            if not isinstance(data["amapSecret"], str):
                raise ValueError("amapSecret must be a string")
            updates["amap_secret"] = data["amapSecret"].strip()
        if updates:
            assignments = ", ".join(f"{column} = ?" for column in updates)
            values = list(updates.values()) + [user_id]
            with self._lock:
                self._conn.execute("INSERT OR IGNORE INTO user_settings (user_id) VALUES (?)",
                                   (user_id,))
                self._conn.execute(f"UPDATE user_settings SET {assignments} WHERE user_id = ?",
                                   values)
                self._conn.commit()
        return self.get_settings(user_id)

    def get_patterns(self, user_id: int) -> List[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT text FROM note_patterns WHERE user_id = ? ORDER BY position",
                (user_id,),
            ).fetchall()
        return dedupe_patterns([row["text"] for row in rows])

    def set_patterns(self, user_id: int, patterns) -> List[str]:
        cleaned = normalize_patterns(patterns)
        with self._lock:
            self._conn.execute("DELETE FROM note_patterns WHERE user_id = ?", (user_id,))
            for position, text in enumerate(cleaned):
                self._conn.execute(
                    "INSERT INTO note_patterns (user_id, position, text) VALUES (?, ?, ?)",
                    (user_id, position, text),
                )
            self._conn.commit()
        return cleaned
