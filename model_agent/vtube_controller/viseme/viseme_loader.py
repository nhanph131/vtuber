import random
from pathlib import Path

import yaml


class VisemeLoader:
    def __init__(self, base_dir: Path | None = None):
        self.base_dir = base_dir or Path(__file__).resolve().parent

    def _resolve_segments(self, segments):
        resolved = []
        for t, v in segments:
            if isinstance(v, list):
                v = random.uniform(v[0], v[1])
            resolved.append((float(t), float(v)))
        return resolved

    def _resolve_motions(self, motions):
        resolved = []
        for motion in motions:
            resolved.append({
                "param_id": motion["param_id"],
                "segments": self._resolve_segments(motion["segments"]),
                "easing": motion.get("easing", "linear"),
            })
        return resolved

    def _resolve_visemes(self, visemes):
        resolved = {}
        for phoneme, motions in visemes.items():
            resolved[phoneme] = self._resolve_motions(motions)
        return resolved

    def load_viseme(self, name="viseme"):
        path = self.base_dir / f"{name}.yaml"
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        visemes = data.get("visemes", data)
        return self._resolve_visemes(visemes=visemes)

    def load(self, name="viseme"):
        # Alias for convenience.
        return self.load_viseme(name)
