from dataclasses import dataclass, field
from typing import Optional, Dict, Any
import time


@dataclass
class VoiceFeatures:
    volume: float
    speed: float
    pitch_mean: float
    pitch_variance: float
    pause_ratio: float


@dataclass
class Perception:
    # raw input
    text: Optional[str] = None

    # inferred signals
    intent: Optional[str] = None
    sentiment: Optional[str] = None
    urgency: float = 0.0

    # interaction metadata
    input_mode: str = "text"
    confidence: float = 1.0

    # timing
    timestamp: float = field(default_factory=time.time)

    # extensible bucket
    extra: Dict[str, Any] = field(default_factory=dict)

    # multimodal
    voice: Optional[VoiceFeatures] = None
