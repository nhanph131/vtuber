import json
from typing import List, Optional
import time

from model_agent.memory.model.memory_model import Memory
from model_agent.memory.core.memory_parser import _get_type_policy, _POLICY


from typing import Any


def _make_hashable(obj: Any) -> Any:
    """Convert lists/dicts to hashable equivalents (tuples) recursively.

    Non-hashable sequences like lists become tuples; dicts become a tuple
    of sorted (key, value) pairs where values are recursively normalized.
    Other objects are returned unchanged.
    """
    if isinstance(obj, list):
        return tuple(_make_hashable(i) for i in obj)
    if isinstance(obj, dict):
        try:
            return tuple((k, _make_hashable(v)) for k, v in sorted(obj.items()))
        except Exception:
            # fallback: use JSON string
            try:
                return json.dumps(obj, sort_keys=True, ensure_ascii=False)
            except Exception:
                return str(obj)
    return obj


class MemoryConsolidator:
    """Consolidator: decay importances, merge similar memories, and cleanup expired.

    Expects `repo` to implement: `find_active() -> List[Memory]`, `update(mem)`,
    `delete(id)`, and `cleanup_expired(...)`.
    """

    def __init__(self, repo: object):
        self.repo = repo

    def run(self, now_ts: Optional[int] = None) -> None:
        now = int(time.time()) if now_ts is None else int(now_ts)
        memories = self.repo.find_active()

        if not memories:
            return

        self.decay(memories, now)
        self.merge(memories)
        self.cleanup()
        
    
    def _decay_factor(self, mem: Memory) -> float:
        tpol = _get_type_policy(mem.memory_type) or {}
        # do not decay core type or pinned memories
        try:
            if mem.memory_type == "core" or bool(getattr(mem, "pinned", False)):
                return 1.0
        except Exception:
            pass

        decay_key = tpol.get("decay") or "medium"
        decay_map = (_POLICY.get("memory", {}) or {}).get("decay_policy", {})
        try:
            base = float(decay_map.get(decay_key, 0.95))
        except Exception:
            base = 0.95

        # incorporate confidence: lower confidence -> faster decay
        conf = 1.0
        try:
            if isinstance(mem.meta, dict) and "confidence" in mem.meta:
                conf = float(mem.meta.get("confidence", 1.0))
        except Exception:
            conf = 1.0

        # exponent approach: if confidence==1 -> factor=base; if confidence==0 -> factor=base**2
        exponent = 1.0 + (1.0 - max(0.0, min(1.0, conf)))
        try:
            return float(base) ** float(exponent)
        except Exception:
            return base

    def decay(self, memories: List[Memory], now_ts: int) -> None:
        """Apply decay factor to `importance` and `meta.confidence` and persist."""
        for m in memories:
            # skip decay for core or pinned
            try:
                if m.memory_type == "core" or bool(getattr(m, "pinned", False)):
                    continue
            except Exception:
                pass

            factor = self._decay_factor(m)
            # decay importance
            try:
                m.importance = max(0.0, min(1.0, float(m.importance) * float(factor)))
            except Exception:
                m.importance = 0.0

            # decay confidence if present in meta (confidence stored in meta)
            try:
                if isinstance(m.meta, dict) and "confidence" in m.meta:
                    m.meta["confidence"] = max(0.0, min(1.0, float(m.meta.get("confidence", 0.0)) * float(factor)))
            except Exception:
                pass

            # do NOT update last_accessed during decay (preserve retrieval timestamp)
            try:
                self.repo.update(m)
            except Exception:
                # if repo.update not available, ignore
                pass

    def merge(self, memories: List[Memory]) -> None:
        """Merge similar memories according to policy.

        Strategy:
        - Only consider memory types where `type_policy.merge_similar` is True.
        - Group by (memory_type, meta.entity, meta.attribute). If `entity` absent,
          fall back to (memory_type, attribute, normalized content prefix).
        - Choose a base memory (highest importance) and merge others into it:
          combine tags, merge meta keys (preserve base), average importance,
          update last_accessed to max, then delete merged records.
        """
        # build groups
        groups = {}
        # collect merged (deleted) items for audit/storage
        merged_items = []
        for m in memories:
            tpol = _get_type_policy(m.memory_type) or {}
            if not tpol.get("merge_similar", False):
                continue

            # use `source` (from meta) as grouping key instead of `entity`
            source = None
            stance = None
            type_key = None
            if isinstance(m.meta, dict):
                source = m.meta.get("source")
                attribute = m.meta.get("attribute")
                stance = m.meta.get("stance")
                type_key = m.meta.get("type")
            else:
                attribute = None

            if attribute is None:
                # fall back to tags or content prefix
                attribute = (m.tags[0] if m.tags else None)

            # include stance in grouping to avoid merging across stance differences
            content_prefix = (m.content or "")[:40]
            if source is None:
                raw_key = (m.memory_type, type_key, attribute, stance, content_prefix)
            else:
                raw_key = (m.memory_type, source, type_key, attribute, stance)

            key = tuple(_make_hashable(k) for k in raw_key)

            groups.setdefault(key, []).append(m)

        # perform merging
        for key, items in groups.items():
            if len(items) < 2:
                continue

            # choose base as highest importance
            base = max(items, key=lambda x: getattr(x, "importance", 0.0))
            others = [i for i in items if i is not base]

            for o in others:
                # merge tags
                try:
                    base.tags = list(dict.fromkeys((base.tags or []) + (o.tags or [])))
                except Exception:
                    pass

                # merge meta: add keys from other that base lacks
                try:
                    if isinstance(base.meta, dict) and isinstance(o.meta, dict):
                        for k, v in o.meta.items():
                            if k not in base.meta:
                                base.meta[k] = v
                except Exception:
                    pass

                # update reinforced count: sum other's reinforced and increment for this merge
                try:
                    b_reinf = int(base.meta.get("reinforced", 0)) if isinstance(base.meta, dict) else 0
                except Exception:
                    b_reinf = 0
                try:
                    o_reinf = int(o.meta.get("reinforced", 0)) if isinstance(o.meta, dict) else 0
                except Exception:
                    o_reinf = 0
                try:
                    if isinstance(base.meta, dict):
                        base.meta["reinforced"] = b_reinf + o_reinf + 1
                except Exception:
                    pass

                # combine importance as weighted average by confidence if available
                try:
                    a_conf = float(base.meta.get("confidence", 1.0))
                except Exception:
                    a_conf = 1.0
                try:
                    b_conf = float(o.meta.get("confidence", 1.0))
                except Exception:
                    b_conf = 1.0
                try:
                    total = a_conf + b_conf
                    if total > 0:
                        base.importance = (base.importance * a_conf + o.importance * b_conf) / total
                        base.importance = max(0.0, min(1.0, float(base.importance)))
                except Exception:
                    # fallback: take max
                    base.importance = max(base.importance, o.importance)

                # update combined confidence (weighted average by previous confidences)
                try:
                    combined_conf = None
                    if total > 0:
                        combined_conf = (a_conf + b_conf) / 2.0
                    else:
                        combined_conf = max(0.0, min(1.0, float(a_conf)))
                    if isinstance(base.meta, dict):
                        base.meta["confidence"] = max(0.0, min(1.0, float(combined_conf)))
                except Exception:
                    pass

                # increase TTL proportionally to the new importance and confidence
                try:
                    old_ttl = int(getattr(base, "ttl", 0) or 0)
                    if old_ttl > 0:
                        conf_val = float(base.meta.get("confidence", 1.0)) if isinstance(base.meta, dict) else 1.0
                        imp_val = float(getattr(base, "importance", 0.0))
                        # factor grows with importance*confidence, cap growth to 3x
                        factor = 1.0 + (imp_val * conf_val)
                        if factor < 1.0:
                            factor = 1.0
                        factor = min(factor, 3.0)
                        base.ttl = int(old_ttl * factor)
                except Exception:
                    pass

                # update last_accessed
                try:
                    base.last_accessed = max(getattr(base, "last_accessed", 0), getattr(o, "last_accessed", 0))
                except Exception:
                    pass

                # persist base update after merging each other
                try:
                    self.repo.update(base)
                except Exception:
                    pass

                # record the other memory into merged_items for storage, then delete
                try:
                    other_id = getattr(o, "id", None)
                except Exception:
                    other_id = None

                try:
                    merged_items.append({
                        "id": other_id,
                        "type": getattr(o, "memory_type", None),
                        "content": getattr(o, "content", None),
                        "importance": getattr(o, "importance", None),
                        "ttl": getattr(o, "ttl", None),
                        "pinned": bool(getattr(o, "pinned", False)),
                        "tags": getattr(o, "tags", None),
                        "meta": getattr(o, "meta", None),
                        "created_at": getattr(o, "created_at", None),
                        "last_accessed": getattr(o, "last_accessed", None),
                    })
                except Exception:
                    pass

                try:
                    if other_id is not None:
                        self.repo.delete(int(other_id))
                except Exception:
                    try:
                        if other_id is not None:
                            self.repo.delete(other_id)
                    except Exception:
                        pass

            # final persist for base
            try:
                self.repo.update(base)
            except Exception:
                pass

        # persist merged items to model_agent/memory/__data__/__storage__/merged.json
        if merged_items:
            try:
                from pathlib import Path

                storage_dir = Path(__file__).resolve().parents[1] / "__data__" / "__storage__"
                storage_dir.mkdir(parents=True, exist_ok=True)

                storage_path = storage_dir / "merged.json"
                if storage_path.exists():
                    try:
                        existing = json.loads(storage_path.read_text(encoding="utf-8"))
                        if not isinstance(existing, list):
                            existing = []
                    except Exception:
                        existing = []
                else:
                    existing = []

                existing.extend(merged_items)
                storage_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                # ignore failures to persist merged items
                pass

    def cleanup(self) -> None:
        now = int(time.time())

        expired_items = []

        # Prefer repository helper if available
        try:
            if hasattr(self.repo, "get_expired"):
                expired = self.repo.get_expired(now_ts=now, limit=None, exclude_pinned=True)
                for m in expired:
                    expired_items.append({
                        "id": getattr(m, "id", None),
                        "type": getattr(m, "memory_type", None),
                        "content": getattr(m, "content", None),
                        "importance": getattr(m, "importance", None),
                        "ttl": getattr(m, "ttl", None),
                        "pinned": bool(getattr(m, "pinned", False)),
                        "tags": getattr(m, "tags", None),
                        "meta": getattr(m, "meta", None),
                        "created_at": getattr(m, "created_at", None),
                        "last_accessed": getattr(m, "last_accessed", None),
                    })
        except Exception:
            expired_items = []

        # Append expired items to storage file
        if expired_items:
            try:
                from pathlib import Path
                from datetime import datetime

                storage_dir = Path(__file__).resolve().parents[1] / "__storage__" / "expired"
                storage_dir.mkdir(parents=True, exist_ok=True)

                # bucket by date (UTC) using the `now` timestamp from this cleanup run
                try:
                    date_str = datetime.utcfromtimestamp(now).strftime("%Y-%m-%d")
                except Exception:
                    # fallback to local date
                    date_str = datetime.now().strftime("%Y-%m-%d")

                storage_path = storage_dir / f"{date_str}.json"
                if storage_path.exists():
                    try:
                        existing = json.loads(storage_path.read_text(encoding="utf-8"))
                        if not isinstance(existing, list):
                            existing = []
                    except Exception:
                        existing = []
                else:
                    existing = []

                existing.extend(expired_items)
                storage_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                # ignore storage failures
                pass

        # Now delete expired rows using repo helper if available, else fall back
        try:
            self.repo.cleanup_expired()
            return
        except Exception:
            pass

        # fallback: delete by id via repo.delete() (preferred) or DB connection
        if expired_items:
            ids = [int(i["id"]) for i in expired_items if i.get("id") is not None]

            # prefer repo.delete for each id if available
            try:
                if hasattr(self.repo, "delete"):
                    for _id in ids:
                        try:
                            self.repo.delete(int(_id))
                        except Exception:
                            pass
                    return
            except Exception:
                pass