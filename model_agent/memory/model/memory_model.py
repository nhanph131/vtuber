import time


class Memory:
    def __init__(
        self,
        memory_type: str,                                    #core | fact | preference | episodic | emotional | interaction
        content: str,                                        #content of memory
        importance: float = 0.5,                             #how much the agent need this memory
        ttl: int | None = None,                              #time to live (second)
        pinned: bool = False,                                #if pinned, it will ignore ttl
        tags: list[str] | None = None,                       #more information
        meta: dict | None = None,                            #JSON type information
        created_at: int | None = None,                       #time created the memory
        last_accessed: int | None = None,                    #last time this memory being use for llm
    ):
        self.memory_type = memory_type             
        self.content = content
        self.importance = max(0.0, min(1.0, importance))
        self.ttl = ttl                                
        self.pinned = pinned
        self.tags = tags or []
        self.meta = meta or {}

        now = int(time.time())
        self.created_at: int = now if created_at is None else int(created_at)
        self.last_accessed: int = now if last_accessed is None else int(last_accessed)

    def is_expire(self) -> bool:
        """Return True if TTL is set and memory has expired."""
        if self.ttl is None:
            return False
        return int(time.time()) >= (self.created_at + int(self.ttl))

    def touch(self) -> None:
        """Update last_accessed to now."""
        self.last_accessed = int(time.time())

    def age(self) -> int:
        """Return age in seconds since creation."""
        return int(time.time()) - int(self.created_at)

    def apply_decay(self, decay_rate: float) -> None:
        """Decay importance by multiplicative decay_rate (0..1).

        decay_rate=0.9 will reduce importance by 10%.
        """
        if decay_rate < 0:
            raise ValueError("decay_rate must be non-negative")
        self.importance = max(0.0, self.importance * float(decay_rate))

    def reinforce(self, amount: float = 0.05) -> None:
        """Increase importance by amount (clamped 0..1)."""
        self.importance = max(0.0, min(1.0, self.importance + float(amount)))

    def score(self, now_ts: int | None = None, recency_weight: float = 0.5, importance_weight: float = 0.5) -> float:
        """Compute a retrieval score combining importance and recency.

        Higher score means more relevant. We normalize recency to [0,1] by a simple decay
        using age and a softmax-like weighting.
        """
        now = int(time.time()) if now_ts is None else int(now_ts)
        age_s = now - int(self.last_accessed)
        # recency score: recent => 1.0, older => decays (use inverse log)
        recency = 1.0 / (1.0 + (age_s / 60.0))  # 60s time constant; tweakable
        score = (importance_weight * float(self.importance)) + (recency_weight * recency)
        return float(score)

    def update_meta(self, **fields) -> None:
        """Update metadata dict keys (used when merging)."""
        for k, v in fields.items():
            self.meta[k] = v

    # Persistence helpers expect a `store` implementing `save(item)` and `load(id)`.
    def save(self, store) -> str:
        """Save this memory via provided store. Returns stored id if applicable."""
        if not hasattr(store, "save"):
            raise AttributeError("store must implement save(item) -> id")
        return store.save(self)

    @classmethod
    def load(cls, store, id: str) -> "Memory | None":
        """Load a Memory by id from provided store. Returns Memory or None."""
        if not hasattr(store, "load"):
            raise AttributeError("store must implement load(id) -> Memory")
        return store.load(id)
 