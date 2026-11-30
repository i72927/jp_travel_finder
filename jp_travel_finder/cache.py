"""本機 SQLite TTL 快取，避免前後一週掃描重複消耗 API 額度。"""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any


class SQLiteTTLCache:
    """輕量級 SQLite Key-Value TTL 快取（確保 Windows 下每次存取後立即關閉檔案控制代碼）。"""

    def __init__(self, db_path: str | Path = ".cache/jp_travel_cache.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS cache_entries (
                        cache_key TEXT PRIMARY KEY,
                        namespace TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        expires_at REAL NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache_entries(expires_at)"
                )

    @staticmethod
    def make_key(namespace: str, params: dict[str, Any]) -> str:
        raw = json.dumps(params, sort_keys=True, ensure_ascii=False, default=str)
        digest = hashlib.sha256(f"{namespace}:{raw}".encode("utf-8")).hexdigest()
        return f"{namespace}:{digest}"

    def get(self, namespace: str, params: dict[str, Any]) -> Any | None:
        key = self.make_key(namespace, params)
        now = time.time()
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                row = conn.execute(
                    "SELECT payload, expires_at FROM cache_entries WHERE cache_key = ?",
                    (key,),
                ).fetchone()
                if not row:
                    return None
                payload, expires_at = row
                if expires_at < now:
                    conn.execute("DELETE FROM cache_entries WHERE cache_key = ?", (key,))
                    return None
                return json.loads(payload)

    def set(
        self,
        namespace: str,
        params: dict[str, Any],
        value: Any,
        ttl_seconds: int = 3600,
    ) -> None:
        key = self.make_key(namespace, params)
        now = time.time()
        expires_at = now + ttl_seconds
        payload = json.dumps(value, ensure_ascii=False, default=str)
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO cache_entries
                        (cache_key, namespace, payload, expires_at, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (key, namespace, payload, expires_at, now),
                )

    def purge_expired(self) -> int:
        now = time.time()
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                cur = conn.execute(
                    "DELETE FROM cache_entries WHERE expires_at < ?", (now,)
                )
                return cur.rowcount
