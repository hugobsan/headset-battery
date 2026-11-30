"""HistoryStore em SQLite."""
import sqlite3
from pathlib import Path

from ..domain import Segment

SCHEMA = """
CREATE TABLE IF NOT EXISTS segment (
    id INTEGER PRIMARY KEY, start REAL NOT NULL, "end" REAL NOT NULL,
    level INTEGER, active INTEGER NOT NULL, source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value INTEGER);
"""
COLUMNS = 'start, "end", level, active, source'


class SqliteStore:
    def __init__(self, path: Path | str, readonly: bool = False):
        if readonly:
            self.db = sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True)
            return
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None)   # autocommit
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")            # íntegro após queda de energia
        self.db.executescript(SCHEMA)

    def last(self) -> Segment | None:
        row = self.db.execute(f"SELECT {COLUMNS} FROM segment ORDER BY id DESC LIMIT 1").fetchone()
        return self._segment(row) if row else None

    def extend(self, end: float) -> None:
        self.db.execute('UPDATE segment SET "end" = ? WHERE id = (SELECT max(id) FROM segment)', (end,))

    def append(self, s: Segment) -> None:
        self.db.execute(f"INSERT INTO segment ({COLUMNS}) VALUES (?, ?, ?, ?, ?)",
                        (s.start, s.end, s.level, s.active, s.source))

    # ponytail: recarrega tudo a cada minuto (dezenas de linhas/dia); passe `since` se um dia pesar
    def load(self, since: float = 0) -> list[Segment]:
        rows = self.db.execute(f'SELECT {COLUMNS} FROM segment WHERE "end" >= ? ORDER BY id', (since,))
        return [self._segment(r) for r in rows]

    def get_alerted(self) -> int | None:
        row = self.db.execute("SELECT value FROM meta WHERE key = 'alerted'").fetchone()
        return row[0] if row else None

    def set_alerted(self, level: int | None) -> None:
        self.db.execute("REPLACE INTO meta VALUES ('alerted', ?)", (level,))

    @staticmethod
    def _segment(row) -> Segment:
        start, end, level, active, source = row
        return Segment(start, end, level, bool(active), source)
