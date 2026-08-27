from __future__ import annotations

import math
import re
from typing import Callable, List, Optional

from model_agent.memory.model.memory_bias import MemoryBias

from model_agent.memory.model.memory_model import Memory


def _tokenize(text: Optional[str]) -> List[str]:
    if not text:
        return []
    # simple tokenizer: lowercase, split non-word
    return [t for t in re.split(r"\W+", text.lower()) if t]
 

def _jaccard(a: List[str], b: List[str]) -> float:
    if not a or not b:
        return 0.0
    sa, sb = set(a), set(b)
    inter = sa.intersection(sb)
    union = sa.union(sb)
    return float(len(inter)) / float(len(union)) if union else 0.0


class MemoryRetriever:
    """Retrieve memories and convert to a prompt.

    Behavior / scoring tiers:
    - Mandatory include: memories with `memory_type=='core'` and any `pinned` memories.
    - Context recall: similarity between input and memory content/tags (Jaccard).
    - Episodic recency: more recent `last_accessed`/`created_at` score higher.
    - Emotional match: compare `current_state` (e.g., emotion/stance) to memory.meta['stance'] or meta['emotion'].

    The `retrieve` method returns top-k memories by computed score, ensuring mandatory
    memories are included.
    """

    def __init__(
        self,
        repo: object,
        similarity_fn: Optional[Callable[[str, str], float]] = None,
        memory_bias: Optional[MemoryBias] = None,
    ):
        self.repo = repo
        # default simple similarity: jaccard on tokens
        self.similarity_fn = similarity_fn or self._simple_similarity
        # memory_bias holds per-memory-type multipliers (excluding 'core').
        # External code should set these on the MemoryBias instance.
        self.memory_bias: MemoryBias = memory_bias or MemoryBias()

    def _simple_similarity(self, a: str, b: str) -> float:
        ta = _tokenize(a)
        tb = _tokenize(b)
        return _jaccard(ta, tb)

    def _episodic_score(self, mem: Memory, now_ts: Optional[int] = None) -> float:
        # recency: use last_accessed if present, else created_at
        now = now_ts or None
        try:
            return float(mem.score(now_ts=now, recency_weight=1.0, importance_weight=0.0))
        except Exception:
            # fallback: approximate by inverse age
            try:
                age = mem.age()
                return 1.0 / (1.0 + (age / 3600.0))
            except Exception:
                return 0.0

    def _emotional_score(self, mem: Memory) -> float:
        """Placeholder emotional scorer.

        This retriever does not accept external `current_state`, so emotional
        scoring is disabled here. Returns 0.0 by default. Can be extended later
        to compute an intrinsic emotional salience from `mem.meta`.
        """
        return 0.0

    def retrieve(
        self,
        input_text: str,
        now_ts: Optional[int] = None,
    ) -> List[Memory]:
        """Fetch active memories from repo, score them by tiers, and return top-k list.

        Repo must implement `find_active()` returning List[Memory].
        Note: this retriever does not accept `current_state`; emotional scoring is
        not performed here. The number of results (`top_k`) is taken from
        `MemoryBias.top_k` when present, otherwise defaults to 10.
        """
        # fetch
        if not hasattr(self.repo, "find_active"):
            raise AttributeError("repo must implement find_active() -> List[Memory]")

        memories = list(self.repo.find_active() or [])
        now = int(now_ts) if now_ts is not None else None

        scored = []

        # component weights: use equal weighting across context/episodic/emotional
        comp_w = {"context": 1.0, "episodic": 1.0, "emotional": 1.0}

        for m in memories:
            try:
                # mandatory score boost for core/pinned
                mandatory_bonus = 0.0
                if getattr(m, "pinned", False) or getattr(m, "memory_type", "") == "core":
                    mandatory_bonus = 100.0

                # context similarity: compare input_text with content + tags
                txt = (m.content or "") + " " + " ".join(m.tags or [])
                context_score = float(self.similarity_fn(input_text or "", txt) or 0.0)

                episodic_score = float(self._episodic_score(m, now_ts=now) or 0.0)

                # emotional score: no external current_state provided in retriever
                # so we keep emotional_score as 0.0 (could be extended later)
                emotional_score = 0.0

                # compute a simple average of the three components
                combined = (
                    float(comp_w.get("context", 0.0)) * context_score
                    + float(comp_w.get("episodic", 0.0)) * episodic_score
                    + float(comp_w.get("emotional", 0.0)) * emotional_score
                )
                # normalize by number of components used (3)
                combined = float(combined) / 3.0
                # apply per-memory-type bias (do not alter 'core' mandatory behavior)
                # apply per-memory-type weight from MemoryBias (if provided)
                try:
                    mt = (getattr(m, "memory_type", "") or "").lower()
                    if mt in ("fact", "semantic"):
                        w_mt = self.memory_bias.fact
                    elif mt == "core":
                        w_mt = None
                    else:
                        w_mt = getattr(self.memory_bias, mt, None)
                    # if no weight provided, default multiplier is 1.0
                    bias_mul = float(w_mt) if (w_mt is not None) else 1.0
                except Exception:
                    bias_mul = 1.0

                combined = float(combined) * bias_mul
                score = float(combined) + float(m.importance or 0.0) * 0.1 + mandatory_bonus
            except Exception:
                score = float(getattr(m, "importance", 0.0))

            scored.append((score, m))

        # sort descending and pick top_k
        scored.sort(key=lambda x: x[0], reverse=True)

        # determine top_k from MemoryBias if provided, fallback to 10
        bk = int(self.memory_bias.top_k) if (getattr(self.memory_bias, "top_k", None) is not None) else 10
        selected = [m for _, m in scored[:bk]]

        # ensure mandatory memories included (core + pinned)
        try:
            mandatory = [m for m in memories if getattr(m, "pinned", False) or getattr(m, "memory_type", "") == "core"]
            # append missing mandatory (preserve order, avoid duplicates)
            for m in mandatory:
                if m not in selected:
                    selected.append(m)
        except Exception:
            pass

        # touch selected memories' last_accessed
        for m in selected:
            try:
                m.touch()
            except Exception:
                pass

        return selected[:bk]

    def convert_to_prompt(self, memories: List[Memory], header: Optional[str] = None) -> str:
        """Convert a list of memories into a compact prompt string.

        The prompt contains a header (optional) and bullet list of memories with type.
        """
        adapter = MemoryPromptAdapter()
        if header:
            base = adapter.to_prompt(memories)
            return f"{header}\n\n{base}" if base else header
        return adapter.to_prompt(memories)
    
    def build_prompt(self, input):
        mem = self.retrieve(input_text=input)
        return self.convert_to_prompt(memories=mem, header=None)
    
class MemoryPromptAdapter:
    """
    Compress memories into human-like recall blocks for LLM prompting.

    The goal is NOT to dump memory, but to provide context the model can reason with.
    """

    MAX_ITEMS = {
        "core": 5,
        "preference": 5,
        "semantic": 6,
        "episodic": 4,
        "emotional": 3,
        "interaction": 4,
    }

    SECTION_TITLES = {
        "core": "Identity & core traits",
        "preference": "User preferences",
        "semantic": "Known facts",
        "episodic": "Relevant past experiences",
        "emotional": "Emotional context",
        "interaction": "Recent interactions",
    }

    def to_prompt(self, memories: List[Memory]) -> str:
        if not memories:
            return ""

        blocks: dict[str, list[str]] = {
            "core": [],
            "preference": [],
            "semantic": [],
            "episodic": [],
            "emotional": [],
            "interaction": [],
        }

        for m in memories:
            line = self._render(m)
            if not line:
                continue

            key = (m.memory_type or "").lower()

            # normalize legacy types
            if key == "fact":
                key = "semantic"

            if key not in blocks:
                key = "semantic"

            if len(blocks[key]) < self.MAX_ITEMS.get(key, 5):
                blocks[key].append(line)

        prompt_parts: List[str] = []

        for key, lines in blocks.items():
            if not lines:
                continue
            title = self.SECTION_TITLES.get(key, key.capitalize())
            prompt_parts.append(
                f"{title}:\n" + "\n".join(lines)
            )

        return "\n\n".join(prompt_parts)

    def _render(self, m: Memory) -> Optional[str]:
        """
        Render a single memory into a concise, prompt-friendly line.
        """
        content = (m.content or "").strip()
        if not content:
            return None

        # Optional metadata enrichment
        suffix = ""

        try:
            if m.meta:
                stance = m.meta.get("stance")
                emotion = m.meta.get("emotion")
                if emotion:
                    suffix += f" (felt {emotion})"
                elif stance:
                    suffix += f" ({stance})"
        except Exception:
            pass

        return f"- {content}{suffix}"



__all__ = ["MemoryRetriever"]


if __name__ == "__main__":
    # Quick demo: mock repo with sample memories and run retrieval
    class _MockRepo:
        def __init__(self, items):
            self._items = items

        def find_active(self):
            return list(self._items)

    # sample memories
    from model_agent.memory.model.memory_model import Memory

    samples = [
        Memory("core", "Agent identity: I am CastorIce, a friendly assistant.", importance=1.0, pinned=True),
        Memory("core", "Agent persona: speaks politely and with humor.", importance=1.0),
        Memory("preference", "User likes green tea.", importance=0.7, tags=["food"]),
        Memory("preference", "User prefers short answers over long explanations.", importance=0.6),
        Memory("preference", "User prefers evening reminders.", importance=0.4, tags=["schedule"]),
        Memory("fact", "The capital of France is Paris.", importance=0.6, tags=["geography"]),
        Memory("fact", "Python's latest stable major version is 3.x.", importance=0.5, tags=["tech"]),
        Memory("fact", "The sun rises in the east.", importance=0.2),
        Memory("episodic", "We met at the cafe yesterday.", importance=0.8),
        Memory("episodic", "User attended the product demo last week.", importance=0.7, tags=["events"]),
        Memory("episodic", "User laughed at a joke about coffee.", importance=0.5),
        Memory("emotional", "User seemed happy after the surprise.", importance=0.6, meta={"stance": "happy"}),
        Memory("emotional", "User was frustrated about a delayed delivery.", importance=0.9, meta={"stance": "frustrated"}),
        Memory("emotional", "User expressed excitement about the trip.", importance=0.7, meta={"stance": "excited"}),
        Memory("interaction", "Previous chat: hello there!", importance=0.4),
        Memory("interaction", "User asked for a coffee recommendation yesterday.", importance=0.5),
        Memory("interaction", "User corrected a fact in the conversation.", importance=0.3),
        Memory("fact", "Water freezes at 0°C at standard pressure.", importance=0.5),
        Memory("preference", "User likes emails with bullet points.", importance=0.45),
        Memory("episodic", "User completed onboarding on 2024-12-01.", importance=0.85, tags=["onboarding"]),
        # --- additional 40 samples ---
        Memory("preference", "User enjoys classical music.", importance=0.34),
        Memory("preference", "User prefers dark mode in apps.", importance=0.5),
        Memory("preference", "User drinks coffee every morning.", importance=0.6, tags=["habit"]),
        Memory("preference", "User dislikes spam emails.", importance=0.4),
        Memory("fact", "The Eiffel Tower is in Paris.", importance=0.55),
        Memory("fact", "The boiling point of water at sea level is 100°C.", importance=0.5),
        Memory("fact", "The speed of sound is ~343 m/s at 20°C.", importance=0.3),
        Memory("fact", "The first programmable computer concept was by Charles Babbage.", importance=0.45),
        Memory("episodic", "User updated their profile picture last month.", importance=0.4),
        Memory("episodic", "User reported a bug in the mobile app yesterday.", importance=0.7),
        Memory("episodic", "User celebrated a birthday with friends.", importance=0.5),
        Memory("episodic", "User bookmarked the tutorial on testing.", importance=0.35),
        Memory("emotional", "User felt anxious before the presentation.", importance=0.8, meta={"stance": "anxious"}),
        Memory("emotional", "User was pleasantly surprised by the update.", importance=0.6, meta={"stance": "pleasant"}),
        Memory("interaction", "User scheduled a call for next Tuesday.", importance=0.6, tags=["schedule"]),
        Memory("interaction", "User left a comment asking for clarification.", importance=0.4),
        Memory("interaction", "User upvoted the feature request.", importance=0.3),
        Memory("fact", "The human genome contains ~3 billion base pairs.", importance=0.45),
        Memory("preference", "User prefers tea over soda.", importance=0.38),
        Memory("episodic", "User completed a marathon last year.", importance=0.6),
        Memory("emotional", "User was nostalgic talking about childhood memories.", importance=0.55, meta={"stance": "nostalgic"}),
        Memory("interaction", "User requested export of their data.", importance=0.7, tags=["privacy"]),
        Memory("interaction", "User unsubscribed from the newsletter.", importance=0.2),
        Memory("fact", "Gold has the chemical symbol Au.", importance=0.25),
        Memory("fact", "Mount Everest is the highest mountain above sea level.", importance=0.5),
        Memory("preference", "User prefers inline code examples.", importance=0.44),
        Memory("episodic", "User tried the beta feature and gave feedback.", importance=0.65),
        Memory("emotional", "User demonstrated gratitude after help.", importance=0.7, meta={"stance": "grateful"}),
        Memory("interaction", "User started a support ticket about billing.", importance=0.8, tags=["billing"]),
        Memory("interaction", "User mentioned a competitor in conversation.", importance=0.3),
        Memory("fact", "There are seven continents on Earth.", importance=0.4),
        Memory("preference", "User likes concise subject lines.", importance=0.33),
        Memory("episodic", "User moved to a new city in 2023.", importance=0.5),
        Memory("emotional", "User seemed proud of their achievement.", importance=0.6, meta={"stance": "proud"}),
        Memory("interaction", "User sent a follow-up message after the meeting.", importance=0.45),
        Memory("fact", "Plants convert CO2 into oxygen via photosynthesis.", importance=0.5),
        Memory("preference", "User prefers walkthrough videos for onboarding.", importance=0.4),
        Memory("episodic", "User joined the webinar on AI ethics.", importance=0.3),
        Memory("emotional", "User reacted negatively to a change in pricing.", importance=0.85, meta={"stance": "negative"}),
        Memory("interaction", "User provided a testimonial quote for marketing.", importance=0.55),
    ]

    repo = _MockRepo(samples)
    # create a MemoryBias to drive retrieval (external code should compute these weights)
    from model_agent.memory.model.memory_bias import MemoryBias

    # example: set per-type weights (sum can be normalized externally if desired)
    bias = MemoryBias(fact=0, preference=0.1, episodic=0.1, emotional=0.5, interaction=0.1, top_k=10)
    retriever = MemoryRetriever(repo, memory_bias=bias)
    selected = retriever.retrieve("hello, how are you")
    prompt = retriever.convert_to_prompt(selected, header=None)
    print("--- Built Prompt ---")
    print(prompt)
    print("--- End Prompt ---")

