import json
import time
from typing import Any, List, Optional

from model_agent.memory.model.memory_bias import MemoryBias
from model_agent.memory.model.memory_model import Memory
from model_agent.memory.core.memory_parser import Parser, map_item_to_memory, _get_thresholds
from model_agent.memory.core.memory_retriever import MemoryRetriever


class MemoryManager:
    """Manager to accept payloads, parse into Memory objects, and optionally persist them.

    Usage:
      mgr = MemoryManager(repo=None)  # repo optional; if None, can be created when saving
      memories = mgr.parse_payload(payload)
      ids = mgr.save_all(memories)  # requires a repository or will create one
    """

    def __init__(self, repo: Optional[object] = None):
        # repo is expected to implement `add(mem: Memory) -> int`
        self.repo = repo
        self._ensure_repo()

    def parse_payload(self, payload: Any) -> List[Memory]:
        """Parse incoming payload (JSON string, list, or dict) into Memory objects."""
        p = Parser(payload)
        items = p.raw_list()
        mems: List[Memory] = []
        for it in items:
            mem = map_item_to_memory(it)
            mems.append(mem)
        return mems

    def _ensure_repo(self):
        if self.repo is None:
            from model_agent.memory.sqlite.repository import MemoryRepository

            self.repo = MemoryRepository()
        return self.repo

    def save_all(self, memories: List[Memory]) -> List[int]:
        """Save memories if they exceed the configured `store_min` threshold.

        Only memories with `importance > store_min` are persisted.
        Returns list of inserted IDs.
        """
        repo = self._ensure_repo()
        ids: List[int] = []

        thresholds = _get_thresholds()
        store_min = float(thresholds.get("store_min", 0.4))

        for m in memories:
            try:
                importance = float(getattr(m, "importance", 0.0))
            except Exception:
                importance = 0.0
            if importance > store_min:
                mid = repo.add(m)
                ids.append(mid)
        return ids

    def parse_and_save(self, payload: Any) -> List[int]:
        mems = self.parse_payload(payload)
        return self.save_all(mems)
    
    def retrieve(
        self,
        input_text: str,
        bias
    ) -> List[Memory]:
        repo = self._ensure_repo()
        ret = MemoryRetriever(repo, memory_bias=bias)
        return ret.build_prompt(input=input_text)

    def auto_clean(self):
        from model_agent.memory.core.memory_consolidator import MemoryConsolidator
        mc = MemoryConsolidator(self.repo)
        mc.run()
        print("dream....")

if __name__ == "__main__":
    # quick self-check
    sample = [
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
    mgr = MemoryManager()
    # mems = mgr.parse_payload(sample)
    # mgr.parse_and_save(sample)
    # print(f"Using inline sample: {len(mems)} items")
    # for m in mems:
    #     out = {
    #         "memory_type": m.memory_type,
    #         "content": m.content,
    #         "importance": m.importance,
    #         "ttl": m.ttl,
    #         "pinned": m.pinned,
    #         "tags": m.tags,
    #         "meta": m.meta,
    #         "created_at": m.created_at,
    #     }
    #     print(json.dumps(out, ensure_ascii=False, indent=2))
    # bias = MemoryBias(fact=0.1, preference=0.2, episodic=0.3,emotional=0.4,interaction=0, top_k=15)
    # mem = mgr.retrieve("hiiiii", bias=bias)
    # print(mem)
    mgr.auto_clean()
    