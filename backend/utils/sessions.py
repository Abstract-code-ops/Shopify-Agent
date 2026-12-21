"""
sessions.py — bounded in-process conversation memory.

Keeps the Pydantic AI message history per session_id so follow-ups like
"tell me more about the second one" work. In-memory and per-process by
design (swap for Redis when running more than one worker).
"""

import time
from collections import OrderedDict
from threading import Lock
from typing import Any

import os

MAX_SESSIONS = int(os.getenv("SESSION_MAX", "1000"))
SESSION_TTL = int(os.getenv("SESSION_TTL", "3600"))         # seconds idle before expiry
MAX_MESSAGES = int(os.getenv("SESSION_MAX_MESSAGES", "20"))  # model messages kept per session


class SessionStore:
    def __init__(self, max_sessions: int = MAX_SESSIONS, ttl: int = SESSION_TTL,
                 max_messages: int = MAX_MESSAGES):
        self._max_sessions = max_sessions
        self._ttl = ttl
        self._max_messages = max_messages
        self._data: OrderedDict[str, tuple[float, list[Any]]] = OrderedDict()
        self._lock = Lock()

    def get(self, session_id: str) -> list[Any]:
        with self._lock:
            item = self._data.get(session_id)
            if not item:
                return []
            ts, messages = item
            if time.time() - ts > self._ttl:
                del self._data[session_id]
                return []
            self._data.move_to_end(session_id)
            return list(messages)

    def set(self, session_id: str, messages: list[Any]) -> None:
        with self._lock:
            self._data[session_id] = (time.time(), self._trim(messages))
            self._data.move_to_end(session_id)
            while len(self._data) > self._max_sessions:
                self._data.popitem(last=False)

    def _trim(self, messages: list[Any]) -> list[Any]:
        """Keep the newest messages, starting on a user turn so a tool call is
        never separated from its tool return (models reject orphaned parts)."""
        if len(messages) <= self._max_messages:
            return list(messages)
        tail = messages[-self._max_messages:]
        for i, m in enumerate(tail):
            if _is_user_prompt(m):
                return list(tail[i:])
        return []


def _is_user_prompt(message: Any) -> bool:
    parts = getattr(message, "parts", None) or []
    return any(type(p).__name__ == "UserPromptPart" for p in parts)


sessions = SessionStore()
