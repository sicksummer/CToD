"""Per-user data contexts: each user has an independent database and image folders."""

import logging
import time
from pathlib import Path
from typing import Dict, Optional

from ctod.common.images import ImageStore
from ctod.common.model import TodoListModel
from ctod.common.storage import TodoRepository

from .accounts import Accounts

log = logging.getLogger(__name__)


class UserContext:
    def __init__(self, user: Dict, user_dir: Path, accounts: Accounts):
        self.user = user
        self.user_id = int(user["id"])
        self.user_dir = Path(user_dir)
        self.accounts = accounts
        self.images_dir = self.user_dir / "images"
        self.pasted_dir = self.user_dir / "pasted"
        self.db_path = self.user_dir / "todos.db"
        self.user_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.pasted_dir.mkdir(parents=True, exist_ok=True)
        self.revision = 0
        self.repo: Optional[TodoRepository] = None
        self.images: Optional[ImageStore] = None
        self.model: Optional[TodoListModel] = None
        self._open()
        self.tick()

    def _open(self) -> None:
        self.repo = TodoRepository(str(self.db_path))
        self.images = ImageStore(self.images_dir)
        self.model = TodoListModel(self.repo, self.images)
        self.cleanup_pasted()

    def reload(self) -> None:
        self._close_model()
        self._open()
        self.tick()
        self.touch()

    def _close_model(self) -> None:
        self.model = None
        if self.repo is not None:
            self.repo.close()
            self.repo = None
        self.images = None

    def close(self) -> None:
        self._close_model()

    def cleanup_pasted(self, max_age_hours: float = 24.0) -> None:
        cutoff = time.time() - max_age_hours * 3600
        try:
            for entry in self.pasted_dir.iterdir():
                try:
                    if entry.is_file() and entry.stat().st_mtime < cutoff:
                        entry.unlink()
                except OSError:
                    pass
        except OSError:
            pass

    def tick(self) -> int:
        changed = 0
        try:
            changed = self.model.roll_repeats()
            changed += self.model.carry_over()
        except Exception:
            log.exception("tick failed for user %s", self.user_id)
        if changed:
            self.touch()
        return changed

    def touch(self) -> int:
        self.revision += 1
        return self.revision

    def settings(self) -> Dict:
        return self.accounts.get_settings(self.user_id)

    @property
    def test_mode(self) -> bool:
        return bool(self.model.testMode)

    def set_test_mode(self, on: bool) -> bool:
        self.model.testMode = bool(on)
        self.touch()
        return self.test_mode

    def image_path(self, name: str) -> Path:
        return self.images_dir / name

    def pasted_path(self, name: str) -> Path:
        return self.pasted_dir / name


class ContextManager:
    def __init__(self, accounts: Accounts, data_dir: Path):
        self.accounts = accounts
        self.data_dir = Path(data_dir)
        self.users_dir = self.data_dir / "users"
        self.users_dir.mkdir(parents=True, exist_ok=True)
        self._contexts: Dict[int, UserContext] = {}
        self._last_tick_minute = -1

    def user_dir(self, user_id: int) -> Path:
        return self.users_dir / str(user_id)

    def get(self, user: Dict) -> UserContext:
        user_id = int(user["id"])
        context = self._contexts.get(user_id)
        if context is None:
            context = UserContext(user, self.user_dir(user_id), self.accounts)
            self._contexts[user_id] = context
        return context

    def drop(self, user_id: int) -> None:
        context = self._contexts.pop(int(user_id), None)
        if context is not None:
            context.close()

    def tick_all(self) -> int:
        changed = 0
        for context in list(self._contexts.values()):
            changed += context.tick()
        return changed

    def maybe_tick(self) -> None:
        minute = int(time.time() // 60)
        if minute != self._last_tick_minute:
            self._last_tick_minute = minute
            self.tick_all()

    def close_all(self) -> None:
        for context in list(self._contexts.values()):
            context.close()
        self._contexts.clear()
