"""Short-lived edit locks kept in memory by the web server.

An app asks for a lock when it opens an event for editing, renews it with its heartbeat and
releases it after saving or cancelling. A lock that is not renewed before its TTL expires is
dropped automatically.
"""

import time
from typing import Callable, Dict, List, Optional, Tuple

LOCK_TTL_SECONDS = 15.0


class EditingLocks:
    def __init__(self, ttl: float = LOCK_TTL_SECONDS,
                 clock: Callable[[], float] = time.monotonic):
        self._ttl = float(ttl)
        self._clock = clock
        self._locks: Dict[Tuple[str, str], Tuple[str, float]] = {}

    def _prune(self, now: Optional[float] = None) -> float:
        now = self._clock() if now is None else now
        expired = [key for key, value in self._locks.items() if value[1] <= now]
        for key in expired:
            self._locks.pop(key, None)
        return now

    def acquire(self, user_id: str, uuid: str, device: str) -> Tuple[bool, str]:
        """Returns (acquired, owner). A lock held by another device is not taken over."""
        now = self._prune()
        key = (str(user_id), str(uuid))
        current = self._locks.get(key)
        if current is not None and current[0] != device:
            return False, current[0]
        self._locks[key] = (device, now + self._ttl)
        return True, device

    def renew(self, user_id: str, uuid: str, device: str) -> bool:
        now = self._prune()
        key = (str(user_id), str(uuid))
        current = self._locks.get(key)
        if current is None or current[0] != device:
            return False
        self._locks[key] = (device, now + self._ttl)
        return True

    def release(self, user_id: str, uuid: str, device: str) -> bool:
        self._prune()
        key = (str(user_id), str(uuid))
        current = self._locks.get(key)
        if current is None:
            return True
        if current[0] != device:
            return False
        self._locks.pop(key, None)
        return True

    def heartbeat(self, user_id: str, device: str,
                  uuids: List[str]) -> Tuple[List[str], List[str]]:
        """Renews the device's locks; returns (kept, lost)."""
        kept: List[str] = []
        lost: List[str] = []
        for uuid in uuids:
            if not isinstance(uuid, str) or not uuid:
                continue
            if self.renew(user_id, uuid, device):
                kept.append(uuid)
            else:
                lost.append(uuid)
        return kept, lost

    def owner(self, user_id: str, uuid: str) -> Optional[str]:
        self._prune()
        current = self._locks.get((str(user_id), str(uuid)))
        return current[0] if current is not None else None

    def clear_user(self, user_id: str) -> None:
        uid = str(user_id)
        for key in [key for key in self._locks if key[0] == uid]:
            self._locks.pop(key, None)
