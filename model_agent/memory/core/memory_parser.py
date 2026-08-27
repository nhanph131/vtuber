import json
import time
from typing import Any, Callable, List

import yaml

from model_agent.memory.model.memory_model import Memory

# load policy config (use pathlib to build a robust path on all OSes)
from pathlib import Path

_POLICY_PATH = Path(__file__).resolve().parents[1] / "config" / "policy.yaml"
try: 
    with _POLICY_PATH.open("r", encoding="utf-8") as f:
        _POLICY = yaml.safe_load(f) or {}
except Exception:
    _POLICY = {}


def _get_type_policy(t: str) -> dict:
    return (_POLICY.get("memory", {}).get("type_policy", {}) or {}).get(t, {})


def _get_default_ttl(bucket: str | None) -> int | None:
    defaults = (_POLICY.get("memory", {}).get("default_ttl", {}) )
    if bucket is None:
        return None
    # if bucket is a numeric string or int, allow it
    if isinstance(bucket, int):
        return bucket
    return defaults.get(bucket)


def _get_thresholds() -> dict:
    return _POLICY.get("memory", {}).get("importance_threshold", {}) or {}


class Parser:
    """Parser for incoming payloads.

    Usage:
      p = Parser(payload)  # payload: JSON string or Python list/dict
      raw = p.raw_list()
      p.process(classify)   # classify is a callable that accepts one item
    """

    def __init__(self, payload: Any):
        # Accept JSON string or Python list/dict
        if isinstance(payload, str):
            try:
                parsed = json.loads(payload)
            except Exception as e:
                raise ValueError(f"Invalid JSON payload: {e}") from e
        else:
            parsed = payload

        # Expect top-level list of items or an object containing a list under a key
        if isinstance(parsed, list):
            self._items = parsed
        elif isinstance(parsed, dict):
            # common keys to consider for wrapped payloads
            if "raw_list" in parsed:
                self._items = parsed["raw_list"]
            elif "items" in parsed:
                self._items = parsed["items"]
            elif "payload" in parsed:
                self._items = parsed["payload"]
            else:
                # treat the dict itself as a single-item list
                self._items = [parsed]
        else:
            raise ValueError("Payload must be a JSON string, list or dict")

    def raw_list(self) -> List[dict]:
        """Return the parsed raw list of items (each item is a dict)."""
        return [i if isinstance(i, dict) else {"content": i} for i in self._items]

    def process(self, classify: Callable[[dict], Any]) -> List[Any]:
        """Call `classify(item)` for each item and return the list of results.

        `classify` should be a callable that accepts a single item (dict) and
        returns any value (or None)."""
        results = []
        for item in self.raw_list():
            res = classify(item)
            results.append(res)
        return results


def map_item_to_memory(item: dict) -> Memory:
    """Map a single input item (from payload) to a `Memory` object using policy.

    - Reads thresholds and type policy from `model_agent/memory/config/policy.yaml`.
    - Sets `pinned` based on policy `pinned: true` or importance >= `pin_min`.
    - Resolves `ttl` by mapping type_policy.ttl bucket to default_ttl values.
    - Places remaining structured fields into `meta`.
    """
    if not isinstance(item, dict):
        raise ValueError("item must be a dict")

    mem_type = item.get("type") or item.get("memory_type") or "fact"

    # importance: prefer provided, else default 0.5
    importance = float(item.get("importance", 0.5))

    # thresholds and per-type policy
    thresholds = _get_thresholds()
    pin_min = float(thresholds.get("pin_min", 0.8))

    type_policy = _get_type_policy(mem_type) or {}

    # determine pinned: policy can force pinned, otherwise by importance
    pinned_policy = bool(type_policy.get("pinned", False))
    pinned = pinned_policy or (importance >= pin_min)

    # ttl resolution
    ttl_bucket = type_policy.get("ttl")
    ttl = _get_default_ttl(ttl_bucket)

    # meta: include source/subtype/attribute/confidence/first_seen and any other keys not mapped
    meta_keys = {"source", "subtype", "attribute", "confidence", "first_seen", "stance", "reinforced"}
    meta = {}
    for k, v in item.items():
        if k in ("content", "type", "memory_type", "importance", "tags"):
            continue
        if k in meta_keys:
            meta[k] = v
        else:
            # keep other fields also under meta
            meta[k] = v

    # ensure `reinforced` stored as int (number of times merged)
    try:
        meta["reinforced"] = int(meta.get("reinforced", 0))
    except Exception:
        meta["reinforced"] = 0

    tags = item.get("tags") or []

    # `first_seen` is the timestamp when the event was first observed; keep
    # it in `meta`. `created_at` must be the time we create the Memory object.
    first_seen_val = item.get("first_seen")
    created_at = int(time.time())
    last_accessed = created_at

    mem = Memory(
        memory_type=mem_type,
        content=item.get("content", ""),
        importance=importance,
        ttl=ttl,
        pinned=pinned,
        tags=tags,
        meta=meta,
        created_at=created_at,
        last_accessed=last_accessed,
    )

    return mem


def _example_classifier(item: dict) -> None:
    """Default simple classifier used for quick testing."""
    typ = item.get("type") or item.get("memory_type") or "unknown"
    print(f"classify -> type={typ} content={item.get('content')}")


if __name__ == "__main__":
    # Inline sample payload for quick testing (covers all types/fields)
    data_sample = [
        {
            "content": "Core system identity: agent name is Castorice.",
            "type": "core",
            "importance": 0.95,
            "tags": ["identity", "system"],
            "source": "system",
            "stance": "neutral",
            "subtype": "identity",
            "attribute": "personality",
            "confidence": 1.0,
            "reinforced": 1,
            "first_seen": 1737440000,
        },
        {
            "content": "Water boils at 100°C at sea level.",
            "type": "fact",
            "importance": 0.6,
            "tags": ["science", "fact"],
            "source": "observation",
            "stance": "neutral",
            "subtype": "belief",
            "attribute": "knowledge",
            "confidence": 0.9,
            "reinforced": 1,
            "first_seen": 1737440100,
        },
        {
            "content": "User prefers short, concise replies.",
            "type": "preference",
            "importance": 0.85,
            "tags": ["user-preference"],
            "source": "user",
            "stance": "positive",
            "subtype": "habit",
            "attribute": "style",
            "confidence": 0.95,
            "reinforced": 1,
            "first_seen": 1737440200,
        },
        {
            "content": "Installed new audio driver during maintenance.",
            "type": "episodic",
            "importance": 0.4,
            "tags": ["maintenance", "audio"],
            "source": "observation",
            "stance": "neutral",
            "subtype": "event",
            "attribute": "appearance",
            "confidence": 0.8,
            "reinforced": 1,
            "first_seen": 1737440300,
        },
        {
            "content": "Felt excited after a successful stream.",
            "type": "emotional",
            "importance": 0.7,
            "tags": ["mood", "stream"],
            "source": "self-thinking",
            "stance": "positive",
            "subtype": "emotion",
            "attribute": "will",
            "confidence": 0.6,
            "reinforced": 1,
            "first_seen": 1737440400,
        },
        {
            "content": "Answered a viewer's question about setup.",
            "type": "interaction",
            "importance": 0.55,
            "tags": ["chat", "support"],
            "source": "others",
            "stance": "neutral",
            "subtype": "goal",
            "attribute": "behavior",
            "confidence": 0.75,
            "reinforced": 1,
            "first_seen": 1737440500,
        },
    ]

    p = Parser(data_sample)
    items = p.raw_list()
    print(f"Using inline sample: {len(items)} items")
    for it in items:
        try:
            m = map_item_to_memory(it)
            out = {
                "memory_type": m.memory_type,
                "content": m.content,
                "importance": m.importance,
                "ttl": m.ttl,
                "pinned": m.pinned,
                "tags": m.tags,
                "meta": m.meta,
                "created_at": m.created_at,
            }
            print(json.dumps(out, ensure_ascii=False, indent=2))
        except Exception as e:
            print("Failed to map item:", e, "item:", it)
