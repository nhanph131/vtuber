from dataclasses import dataclass
from typing import Optional


@dataclass
class MemoryBias:
    """Simple container for per-memory-type weights.

    This class intentionally does not initialize weights; external code is
    expected to compute and set these weights (so their sum can be normalized
    externally to 1.0 if desired).

    Fields correspond to the non-core memory types supported by the system.
    """
    fact: Optional[float] = None
    preference: Optional[float] = None
    episodic: Optional[float] = None
    emotional: Optional[float] = None
    interaction: Optional[float] = None
    # number of memories to return when used by MemoryRetriever
    top_k: Optional[int] = None
