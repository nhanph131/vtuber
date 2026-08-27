from __future__ import annotations

from pathlib import Path
import json
import time
from typing import Any, Dict, Optional

from ..model.perception import Perception, VoiceFeatures


class PerceptionManager:
    """
    Perception is INTERNAL.
    Outside world never touches Perception directly.
    """

    def __init__(self, data_dir: Path | str | None = None):
        if data_dir is None:
            data_dir = Path(__file__).resolve().parents[1] / "__data__"

        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.log_path = self.data_dir / "perception_log.jsonl"
        self.input_path = self.data_dir / "perception.json"

        self._last_event_id: Optional[str] = None
        self._current: Optional[Perception] = None

    # ---------- Creation (internal) ----------

    def _from_dict(self, data: Dict[str, Any]) -> Perception:
        voice_data = data.get("voice")
        voice = VoiceFeatures(**voice_data) if voice_data else None

        p = Perception(
            text=data.get("text"),
            intent=data.get("intent"),
            sentiment=data.get("sentiment"),
            urgency=data.get("urgency", 0.0),
            input_mode=data.get("input_mode", "file"),
            confidence=data.get("confidence", 1.0),
            timestamp=time.time(),
            extra={"event_id": data.get("id")},
            voice=voice,
        )
        self._append_log(p)
        return p

    # ---------- File watcher ----------

    def poll(self) -> bool:
        """
        Poll perception.json.
        Return True if NEW user input arrived.
        """
        if not self.input_path.exists():
            return False

        try:
            with self.input_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return False

        if not isinstance(data, dict):
            return False

        id = data.get("id")
        if id is None or id == 0:
            return False
        
        if id == self._last_event_id:
            return False

        self._last_event_id = id
        self._current = self._from_dict(data)
        return True

    # ---------- Prompt builder ----------

    def build_prompt(self, isUser= True) -> Optional[str]:
        """
        Build prompt from INTERNAL perception.
        Outside never sees Perception.
        """
        if self._current is None:
            return None

        p = self._current
        lines: list[str] = []

        ts = time.strftime(
            "%Y-%m-%d %H:%M:%S",
            time.localtime(p.timestamp),
        )
        lines.append(f"Time: {ts}")
        lines.append(f"Mode: {p.input_mode}")

        if isUser:
            if p.text:
                lines.append(f"User input: {p.text}")
    
        if p.intent:
            lines.append(f"Intent: {p.intent}")

        if p.sentiment:
            lines.append(f"Sentiment: {p.sentiment}")

        if p.urgency > 0:
            lines.append(f"Urgency: {p.urgency:.2f}")

        if p.voice:
            v = p.voice
            lines.append(
                "Voice: "
                f"volume={v.volume:.2f}, "
                f"speed={v.speed:.2f}, "
                f"pitch_mean={v.pitch_mean:.1f}, "
                f"pause_ratio={v.pause_ratio:.2f}"
            )

        # if p.extra:
        #     lines.append("Context:")
        #     for k, v in p.extra.items():
        #         lines.append(f"- {k}: {v}")

        return "\n".join(lines).strip()

    # ---------- Persistence ----------

    def _append_log(self, perception: Perception) -> None:
        entry = perception.__dict__.copy()

        if entry.get("extra") is None:
            entry["extra"] = {}

        if perception.voice:
            entry["voice"] = perception.voice.__dict__
        else:
            entry["voice"] = None

        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False))
            f.write("\n")

    def get_user_input(self):
        return self._current.text
    
    def get_except_user_input(self):
        pass