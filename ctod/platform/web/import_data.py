"""Importing a desktop CToD data archive (todos.db + images/) into a web account."""

import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from typing import List, Optional, Set, Tuple

from ctod.common.storage import TodoRepository

MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024
MAX_ENTRIES = 50_000
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class ImportFailure(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail or code


def _member_path(name: str) -> str:
    path = name.replace("\\", "/")
    if path.startswith("/") or _DRIVE_RE.match(path):
        raise ImportFailure("unsafe_path", name)
    parts = [part for part in path.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise ImportFailure("unsafe_path", name)
    return "/".join(parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == 0o120000


def _referenced_images(db_path: Path) -> Set[str]:
    names: Set[str] = set()
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute("SELECT images FROM todos").fetchall()
    finally:
        conn.close()
    for (raw,) in rows:
        try:
            values = json.loads(raw or "[]")
        except (TypeError, ValueError):
            continue
        if not isinstance(values, list):
            continue
        for value in values:
            if isinstance(value, str) and value and "/" not in value and "\\" not in value \
                    and value not in (".", ".."):
                names.add(value)
    return names


def _validate_database(db_path: Path) -> None:
    try:
        conn = sqlite3.connect(str(db_path))
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise ImportFailure("invalid_database", "integrity check failed")
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='todos'"
            ).fetchone()
            if table is None:
                raise ImportFailure("invalid_database", "no todos table")
        finally:
            conn.close()
        repo = TodoRepository(str(db_path))
        repo.close()
    except ImportFailure:
        raise
    except (sqlite3.DatabaseError, ValueError, OSError) as exc:
        raise ImportFailure("invalid_database", str(exc))


def _find_database_members(archive: zipfile.ZipFile) -> List[Tuple[str, zipfile.ZipInfo]]:
    matches = []
    for info in archive.infolist():
        if info.is_dir():
            continue
        path = _member_path(info.filename)
        if path.rsplit("/", 1)[-1].lower() == "todos.db" and path.count("/") <= 1:
            matches.append((path, info))
    if not matches:
        raise ImportFailure("no_database", "the archive contains no todos.db")
    if len(matches) > 1:
        depths = [path.count("/") for path, _ in matches]
        if len(set(depths)) > 1:
            shallowest = min(depths)
            matches = [match for match in matches if match[0].count("/") == shallowest]
        if len(matches) > 1:
            raise ImportFailure("no_database", "more than one todos.db in the archive")
    return matches


def extract_archive(archive_path: Path, work_dir: Path) -> Path:
    """Validate the zip and extract a clean user data folder into work_dir/imported."""
    try:
        archive = zipfile.ZipFile(str(archive_path))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ImportFailure("invalid_zip", str(exc))
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ImportFailure("too_large", "too many files")
        total = 0
        for info in infos:
            _member_path(info.filename)
            if _is_symlink(info):
                raise ImportFailure("unsafe_path", info.filename)
            total += max(0, int(info.file_size))
            if total > MAX_UNCOMPRESSED_BYTES:
                raise ImportFailure("too_large", "the archive is too large when unpacked")
        matches = _find_database_members(archive)
        db_member, db_info = matches[0]
        prefix = db_member.split("/", 1)[0] + "/" if "/" in db_member else ""
        out_dir = work_dir / "imported"
        out_dir.mkdir(parents=True, exist_ok=True)
        db_path = out_dir / "todos.db"
        try:
            with archive.open(db_info) as source, open(db_path, "wb") as target:
                shutil.copyfileobj(source, target)
        except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
            raise ImportFailure("invalid_zip", str(exc))
        _validate_database(db_path)
        wanted = _referenced_images(db_path)
        images_dir = out_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        image_prefix = prefix + "images/"
        for info in infos:
            if info.is_dir():
                continue
            path = _member_path(info.filename)
            if not path.startswith(image_prefix):
                continue
            name = path[len(image_prefix):]
            if "/" in name or name not in wanted:
                continue
            target = images_dir / name
            try:
                with archive.open(info) as source, open(target, "wb") as destination:
                    shutil.copyfileobj(source, destination)
            except (OSError, zipfile.BadZipFile, RuntimeError):
                try:
                    target.unlink()
                except OSError:
                    pass
    return out_dir


def import_archive(data: bytes, work_parent: Path) -> Path:
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ImportFailure("too_large", "the archive is too large")
    work_parent = Path(work_parent)
    work_parent.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix=".import-", dir=str(work_parent)))
    try:
        archive_path = work_dir / "upload.zip"
        archive_path.write_bytes(data)
        imported = extract_archive(archive_path, work_dir)
        try:
            archive_path.unlink()
        except OSError:
            pass
        return imported
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise


def replace_user_data(context, data: bytes) -> None:
    """Replace a user's database and images with the uploaded archive, then reload it."""
    user_dir = context.user_dir
    work_dir = Path(tempfile.mkdtemp(prefix=".import-", dir=str(user_dir.parent)))
    imported = work_dir / "imported"
    try:
        archive_path = work_dir / "upload.zip"
        archive_path.write_bytes(data)
        imported = extract_archive(archive_path, work_dir)
        context.close()
        backup = work_dir / "backup"
        if user_dir.exists():
            user_dir.rename(backup)
        try:
            imported.rename(user_dir)
        except Exception:
            if backup.exists() and not user_dir.exists():
                backup.rename(user_dir)
            raise
        (user_dir / "images").mkdir(parents=True, exist_ok=True)
        (user_dir / "pasted").mkdir(parents=True, exist_ok=True)
        context.reload()
    except ImportFailure:
        raise
    except Exception as exc:
        raise ImportFailure("import_failed", str(exc))
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
