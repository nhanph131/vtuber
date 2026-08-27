import json
import time
from typing import List, Optional

from model_agent.memory.sqlite.database import SQLiteDB
from model_agent.memory.model.memory_model import Memory



class MemoryRepository:
    def __init__(self, db: Optional[SQLiteDB] = None, db_path: Optional[str] = None):
        self.db = db if db is not None else SQLiteDB(db_path)

    def add(self, mem: Memory) -> int:
        conn = self.db.get_conn()
        cur = conn.cursor()
        tags_json = json.dumps(mem.tags, ensure_ascii=False)
        meta_json = json.dumps(mem.meta, ensure_ascii=False)
        cur.execute(
            """
            INSERT INTO memory (type, content, importance, ttl, pinned, tags, meta, created_at, last_accessed)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mem.memory_type,
                mem.content,
                float(mem.importance),
                None if mem.ttl is None else int(mem.ttl),
                1 if mem.pinned else 0,
                tags_json,
                meta_json,
                int(mem.created_at),
                int(mem.last_accessed),
            ), 
        )
        conn.commit() 
        mem_id = cur.lastrowid
        # attach id to memory instance for convenience
        setattr(mem, "id", mem_id)
        return mem_id

    def get_by_id(self, mem_id: int) -> Optional[Memory]:
        conn = self.db.get_conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM memory WHERE id = ?", (int(mem_id),))
        row = cur.fetchone()
        if not row:
            return None
        mem = self._row_to_memory(row)
        setattr(mem, "id", row["id"])
        return mem

    def update(self, mem: Memory) -> None:
        if not hasattr(mem, "id"):
            raise ValueError("Memory instance must have 'id' attribute to update")
        conn = self.db.get_conn()
        cur = conn.cursor()
        tags_json = json.dumps(mem.tags, ensure_ascii=False)
        meta_json = json.dumps(mem.meta, ensure_ascii=False)
        cur.execute(
            """
            UPDATE memory SET
                type = ?, content = ?, importance = ?, ttl = ?, pinned = ?, tags = ?, meta = ?, created_at = ?, last_accessed = ?
            WHERE id = ?
            """,
            (
                mem.memory_type,
                mem.content,
                float(mem.importance),
                None if mem.ttl is None else int(mem.ttl),
                1 if mem.pinned else 0,
                tags_json,
                meta_json,
                int(mem.created_at),
                int(mem.last_accessed),
                int(mem.id),
            ),
        )
        conn.commit()

    def delete(self, mem_id: int) -> None:
        conn = self.db.get_conn()
        cur = conn.cursor()
        cur.execute("DELETE FROM memory WHERE id = ?", (int(mem_id),))
        conn.commit()

    # domain specific queries
    def find_by_type(self, type: str) -> List[Memory]:
        conn = self.db.get_conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM memory WHERE type = ? ORDER BY last_accessed DESC", (type,))
        rows = cur.fetchall()
        return [self._attach_id(self._row_to_memory(r), r["id"]) for r in rows]

    def search_content(self, query: str, top_k: int = 10) -> List[Memory]:
        """Search memory content using FTS5 virtual table and return Memory objects.

        Executes the FTS query directly using the DB connection so repository
        can control result mapping and ordering.
        """
        conn = self.db.get_conn()
        cur = conn.cursor()
        cur.execute(
            "SELECT m.* FROM memory_fts f JOIN memory m ON m.id = f.rowid WHERE memory_fts MATCH ? ORDER BY m.last_accessed DESC LIMIT ?",
            (query, int(top_k)),
        )
        rows = cur.fetchall()
        return [self._attach_id(self._row_to_memory(r), r["id"]) for r in rows]

    def find_by_tags(self, tags: List[str], use_content_search: bool = False, top_k: int = 10) -> List[Memory]:
        """Find memories matching tags. If `use_content_search` is True, each tag is
        treated as a content query against the FTS index (faster and more semantic).
        """
        results = []
        if use_content_search:
            for tag in tags:
                for m in self.search_content(tag, top_k=top_k):
                    results.append(m)
        else:
            # simple approach: match any tag by searching JSON text for the tag string
            conn = self.db.get_conn()
            cur = conn.cursor()
            for tag in tags:
                like = f'%"{tag}"%'
                cur.execute("SELECT * FROM memory WHERE tags LIKE ? ORDER BY last_accessed DESC", (like,))
                for r in cur.fetchall():
                    results.append(self._attach_id(self._row_to_memory(r), r["id"]))

        # dedupe by id while preserving order
        seen = set()
        deduped = []
        for m in results:
            mid = getattr(m, "id", None)
            if mid in seen:
                continue
            seen.add(mid)
            deduped.append(m)
        return deduped

    def find_active(self) -> List[Memory]:
        # active = not expired (ttl is null or created_at + ttl > now)
        conn = self.db.get_conn()
        cur = conn.cursor()
        now = int(time.time())
        cur.execute(
            "SELECT * FROM memory WHERE ttl IS NULL OR (created_at + ttl) > ? ORDER BY last_accessed DESC",
            (now,)
        )
        rows = cur.fetchall()
        return [self._attach_id(self._row_to_memory(r), r["id"]) for r in rows]

    def cleanup_expired(self, now_ts: int | None = None, limit: int | None = None, exclude_pinned: bool = True) -> int:
        """Delete expired memories from DB.

        - now_ts: optional unix timestamp to evaluate expiry against (defaults to now)
        - limit: optional cap on number of rows to delete in this call
        - exclude_pinned: if True, do not delete rows with pinned=1

        Returns number of rows deleted.
        """
        conn = self.db.get_conn()
        cur = conn.cursor()
        now = int(time.time()) if now_ts is None else int(now_ts)

        if limit is None:
            # Bulk delete
            if exclude_pinned:
                cur.execute(
                    "DELETE FROM memory WHERE ttl IS NOT NULL AND (created_at + ttl) <= ? AND pinned = 0",
                    (now,)
                )
            else:
                cur.execute(
                    "DELETE FROM memory WHERE ttl IS NOT NULL AND (created_at + ttl) <= ?",
                    (now,)
                )
            deleted = cur.rowcount
            conn.commit()
            return int(deleted or 0)

        # Limited delete: select ids then delete by id to ensure limit honored
        if exclude_pinned:
            cur.execute(
                "SELECT id FROM memory WHERE ttl IS NOT NULL AND (created_at + ttl) <= ? AND pinned = 0 ORDER BY created_at LIMIT ?",
                (now, int(limit)),
            )
        else:
            cur.execute(
                "SELECT id FROM memory WHERE ttl IS NOT NULL AND (created_at + ttl) <= ? ORDER BY created_at LIMIT ?",
                (now, int(limit)),
            )

        rows = cur.fetchall()
        ids = [int(r["id"]) for r in rows]
        if not ids:
            return 0

        cur.executemany("DELETE FROM memory WHERE id = ?", [(i,) for i in ids])
        deleted = cur.rowcount
        conn.commit()
        return int(deleted or len(ids))

    def get_expired(self, now_ts: int | None = None, limit: int | None = None, exclude_pinned: bool = True) -> List[Memory]:
        """Return a list of expired Memory objects.

        - now_ts: optional unix timestamp to evaluate expiry against (defaults to now)
        - limit: optional cap on number of rows to return
        - exclude_pinned: if True, exclude pinned memories
        """
        conn = self.db.get_conn()
        cur = conn.cursor()
        now = int(time.time()) if now_ts is None else int(now_ts)

        if limit is None:
            if exclude_pinned:
                cur.execute(
                    "SELECT * FROM memory WHERE ttl IS NOT NULL AND (created_at + ttl) <= ? AND pinned = 0 ORDER BY created_at",
                    (now,)
                )
            else:
                cur.execute(
                    "SELECT * FROM memory WHERE ttl IS NOT NULL AND (created_at + ttl) <= ? ORDER BY created_at",
                    (now,)
                )
        else:
            if exclude_pinned:
                cur.execute(
                    "SELECT * FROM memory WHERE ttl IS NOT NULL AND (created_at + ttl) <= ? AND pinned = 0 ORDER BY created_at LIMIT ?",
                    (now, int(limit)),
                )
            else:
                cur.execute(
                    "SELECT * FROM memory WHERE ttl IS NOT NULL AND (created_at + ttl) <= ? ORDER BY created_at LIMIT ?",
                    (now, int(limit)),
                )

        rows = cur.fetchall()
        return [self._attach_id(self._row_to_memory(r), r["id"]) for r in rows]

    # helpers
    def _row_to_memory(self, row) -> Memory:
        tags = []
        meta = {}
        try:
            tags = json.loads(row["tags"]) if row["tags"] else []
        except Exception:
            tags = []
        try:
            meta = json.loads(row["meta"]) if row["meta"] else {}
        except Exception:
            meta = {}
        mem = Memory(
            memory_type=row["type"],
            content=row["content"],
            importance=row["importance"] or 0.0,
            ttl=row["ttl"],
            pinned=bool(row["pinned"]),
            tags=tags,
            meta=meta,
            created_at=row["created_at"],
            last_accessed=row["last_accessed"],
        )
        return mem

    def _attach_id(self, mem: Memory, id_val: int) -> Memory:
        setattr(mem, "id", int(id_val))
        return mem

if __name__ == "__main__":
    db = SQLiteDB()
    db.connect()

    repo = MemoryRepository(db)

    # Delete all rows in the `memory` table
    conn = db.get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM memory")
    deleted = cur.rowcount
    conn.commit()
    print(f"deleted={int(deleted or 0)}")

    db.close()
