# presets/preset_loader.py

import random
from pathlib import Path

import yaml


class PresetLoader:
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

    def load_motion(self, name):
        path = self.base_dir / f"{name}.yaml"
        with open(path, "r", encoding="utf-8") as f:
            motions = yaml.safe_load(f)["motions"]
            return self._resolve_motions(motions=motions)

    def load(self, name):
        # Backwards compatible alias; prefer load_motion.
        return self.load_motion(name)



