import sqlite3
from pathlib import Path
from model_agent.memory.config.config import DB_PATH


class SQLiteDB:
    def __init__(self, db_path: str | None = None):
        # Use provided path or default from config
        path = db_path if db_path is not None else DB_PATH
        self.db_path = Path(path)
        # ensure parent storage dir exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn: sqlite3.Connection | None = None

    def connect(self):
        if self.conn is None:
            # use check_same_thread=False for potential multi-threaded access
            self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self._init_db() 
            print("Connected to DB")

    def _init_db(self):
        cursor = self.conn.cursor()
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            content TEXT NOT NULL,
            importance REAL,
            ttl INTEGER,
            pinned INTEGER,
            tags TEXT,
            meta TEXT,
            created_at INTEGER,
            last_accessed INTEGER
        )
        """)
        # Index to speed up queries filtering by `type`
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_memory_type ON memory(type)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_memory_importance ON memory(importance)")
        # Index to accelerate expiration/cleanup checks (created_at + ttl)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_memory_expire ON memory(created_at, ttl)")
        # Full-text search virtual table (FTS5) and triggers to keep it in sync
        # Requires SQLite compiled with FTS5 support (standard Python builds include it).
        cursor.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(content, content='memory', content_rowid='id')"
        )

        # Insert trigger: add row to FTS table
        cursor.execute(
            """
            CREATE TRIGGER IF NOT EXISTS memory_ai AFTER INSERT ON memory BEGIN
                INSERT INTO memory_fts(rowid, content) VALUES (new.id, new.content);
            END;
            """
        )

        # Delete trigger: remove row from FTS index
        cursor.execute(
            """
            CREATE TRIGGER IF NOT EXISTS memory_ad AFTER DELETE ON memory BEGIN
                INSERT INTO memory_fts(memory_fts, rowid, content) VALUES('delete', old.id, old.content);
            END;
            """
        )

        # Update trigger: delete old and insert new content
        cursor.execute(
            """
            CREATE TRIGGER IF NOT EXISTS memory_au AFTER UPDATE ON memory BEGIN
                INSERT INTO memory_fts(memory_fts, rowid, content) VALUES('delete', old.id, old.content);
                INSERT INTO memory_fts(rowid, content) VALUES (new.id, new.content);
            END;
            """
        )
        self.conn.commit()

    def get_conn(self) -> sqlite3.Connection:
        if self.conn is None:
            self.connect()
        return self.conn
    

    def close(self):
        if self.conn:
            self.conn.close()
            self.conn = None




