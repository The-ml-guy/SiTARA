import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from sitara.core.paths import DB_DIR


class SessionHistoryStore:
    """
    SQLite + FTS5 full-text conversation archive (data/db/history.db).
    Allows searching older conversations beyond the 20-message ShortTermMemory window.
    """

    _instance: Optional["SessionHistoryStore"] = None
    _inst_lock = threading.Lock()

    def __init__(self, db_path: Optional[Path] = None) -> None:
        path = Path(db_path) if db_path else (DB_DIR / "history.db")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = str(path)
        self._lock = threading.Lock()
        self._init_db()

    @classmethod
    def get_instance(cls) -> "SessionHistoryStore":
        if cls._instance is None:
            with cls._inst_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, check_same_thread=False)

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts
                USING fts5(content, role, content='messages', content_rowid='id')
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
                    INSERT INTO messages_fts(rowid, content, role)
                    VALUES (new.id, new.content, new.role);
                END
                """
            )
            conn.commit()

    def add_message(self, role: str, content: str) -> None:
        if not content or not content.strip():
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
                (role, content, time.time()),
            )
            conn.commit()

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        cleaned = query.strip()
        if not cleaned:
            return []
        # Escape FTS5 special characters by quoting tokens
        tokens = [t.replace('"', '""') for t in cleaned.split() if t]
        if not tokens:
            return []
        fts_query = " ".join(f'"{t}"' for t in tokens)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.id, m.role, m.content, m.created_at
                FROM messages_fts f
                JOIN messages m ON m.id = f.rowid
                WHERE messages_fts MATCH ?
                ORDER BY rank, m.id DESC
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()
        return [
            {"id": r[0], "role": r[1], "content": r[2], "created_at": r[3]}
            for r in rows
        ]
