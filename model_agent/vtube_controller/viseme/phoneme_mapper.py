import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

try:
    from viseme.viseme_loader import VisemeLoader
except ImportError:
    sys.path.append(str(Path(__file__).resolve().parent.parent))
    from viseme.viseme_loader import VisemeLoader


class PhonemeMapper:
    """
    Compile phoneme timeline into motor-level viseme motions.

    Input:
        [
          {"phoneme": "ai", "start": 0.12, "end": 0.25, "strength": 0.8},
          ...
        ]

    Output:
        [
          {
            "param_id": "MouthOpen",
            "segments": [(t0, v0), (t1, v1), ...],
            "easing": "linear"
          },
          ...
        ]

    Notes:
    - Absolute time (seconds)
    - Viseme template defines SHAPE, compiler defines TIMING
    """

    def __init__(
        self,
        viseme_loader: Optional[VisemeLoader] = None,
        viseme_name: str = "viseme",
        base_dir: Optional[Path] = None,
        crossfade_ratio: float = 0.25,   # 25% overlap
        max_crossfade: float = 0.035,    # hard cap
    ):
        self.base_dir = base_dir or Path(__file__).resolve().parent
        self.viseme_loader = viseme_loader or VisemeLoader(base_dir=self.base_dir)
        self.viseme_map = self.viseme_loader.load_viseme(name=viseme_name)

        self.crossfade_ratio = crossfade_ratio
        self.max_crossfade = max_crossfade

    # ==========================================================
    # Internal helpers
    # ==========================================================

    @staticmethod
    def _template_duration(segments) -> float:
        """Assume last keyframe defines template duration."""
        if not segments:
            return 0.0
        return float(segments[-1][0])

    @staticmethod
    def _normalize_segments(segments, eps: float = 1e-4):
        """Remove duplicated timestamps and keep last value."""
        normalized = []
        for t, v in segments:
            if normalized and abs(normalized[-1][0] - t) < eps:
                normalized[-1] = (t, v)
            else:
                normalized.append((t, v))
        return normalized

    def _scale_segments(
        self,
        segments,
        start: float,
        duration: float,
        strength: float,
    ):
        """
        Scale template segments to phoneme duration and offset by start time.
        """
        template_dur = self._template_duration(segments)
        if template_dur <= 0:
            return []

        time_scale = duration / template_dur
        out = []

        for t, v in segments:
            out.append((
                start + t * time_scale,
                float(v) * strength,
            ))

        return out

    def _crossfade(self, start: float, duration: float):
        fade = min(duration * self.crossfade_ratio, self.max_crossfade)
        return start - fade, duration + fade

    # ==========================================================
    # Public API
    # ==========================================================

    def compile(self, events: List[dict]) -> List[dict]:
        """
        Compile phoneme events into viseme motion specs.
        """
        combined: Dict[str, Dict] = {}

        events = sorted(events, key=lambda e: float(e.get("start", 0.0)))

        for event in events:
            phoneme = event.get("phoneme", "").lower()
            start = float(event.get("start", 0.0))
            end = float(event.get("end", start))
            strength = float(event.get("strength", 1.0))

            duration = max(end - start, 0.001)
            motions = self.viseme_map.get(phoneme)

            if not motions:
                continue

            # Apply crossfade
            start, duration = self._crossfade(start, duration)

            for motion in motions:
                param_id = motion["param_id"]
                easing = motion.get("easing", "linear")

                scaled = self._scale_segments(
                    motion["segments"],
                    start=start,
                    duration=duration,
                    strength=strength,
                )

                if not scaled:
                    continue

                if param_id not in combined:
                    combined[param_id] = {
                        "param_id": param_id,
                        "segments": [],
                        "easing": easing,
                    }

                combined[param_id]["segments"].extend(scaled)

        # Final cleanup
        output = []
        for motion in combined.values():
            motion["segments"].sort(key=lambda s: s[0])
            motion["segments"] = self._normalize_segments(motion["segments"])
            output.append(motion)

        # Stable order
        output.sort(key=lambda m: m["param_id"])
        return output

    def compile_file(self, input_path: Path | str) -> List[dict]:
        path = Path(input_path)
        with open(path, "r", encoding="utf-8") as f:
            events = json.load(f)
        return self.compile(events)


    def compile_payload(self, events: List[dict]) -> List[dict]:
        """Alias to `compile` for clarity when passing in-memory payloads."""
        return self.compile(events)


# ==========================================================
# Debug
# ==========================================================

if __name__ == "__main__":
    loader = VisemeLoader()
    compiler = PhonemeMapper(viseme_loader=loader)
    motions = compiler.compile_file("viseme/input.json")
    for m in motions:
        print(m)
