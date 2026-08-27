from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml


class BodyMapper:
    """Load `body.yaml` definitions and compile input actions into motions.

    Usage:
        mapper = BodyMapper(path_to_body_yaml)
        motions = mapper.compile_file(path_to_input_json)
        mapper.apply_to_driver(motion_driver, motions)
    """

    def __init__(self, body_yaml: str | Path | None = None):
        self.body_yaml = Path(body_yaml) if body_yaml is not None else Path(__file__).with_name("body.yaml")
        self._data: Dict[str, Any] = {}
        self._load_definitions()

    # --- Loading ---
    def _load_definitions(self) -> None:
        if not self.body_yaml.exists():
            raise FileNotFoundError(f"body.yaml not found: {self.body_yaml}")

        with self.body_yaml.open("r", encoding="utf-8") as f:
            self._data = yaml.safe_load(f) or {}

        # Ensure expected keys
        self._ranges: Dict[str, Tuple[float, float]] = {
            k: tuple(v) for k, v in (self._data.get("ranges", {}) or {}).items()
        }
        self._parts: Dict[str, Any] = self._data.get("parts", {}) or {}

    def get_definitions(self) -> Dict[str, Any]:
        return {"ranges": self._ranges, "parts": self._parts}

    # --- Public compile helpers ---
    def compile_file(
        self,
        input_path: str | Path,
        *,
        default_duration: Optional[float] = None,
        easing: str = "linear",
    ) -> List[Dict[str, Any]]:
        p = Path(input_path)
        with p.open("r", encoding="utf-8") as f:
            payload = json.load(f)
        return self.build_motions(payload, duration_scale=1.0, default_duration=default_duration, easing=easing)

    def compile_payload(
        self,
        payload: Dict[str, Any],
        *,
        default_duration: Optional[float] = None,
        easing: str = "linear",
    ) -> List[Dict[str, Any]]:
        """Build motions from an in-memory payload dict (no file I/O)."""
        return self.build_motions(payload, duration_scale=1.0, default_duration=default_duration, easing=easing)

    def build_motions(
        self,
        payload: Dict[str, Any],
        *,
        duration_scale: float = 1.0,
        default_duration: Optional[float] = None,
        easing: str = "linear",
    ) -> List[Dict[str, Any]]:
        """Build motion specs from payload.

        Expected payload shape (flexible):
          - {"actions": [ {"part": "eyes", "intent": "blink", "side": "left", "intensity": 1.0 }, ... ] }
          - or a single action dict
        """

        # accept both `actions` and legacy `action` keys (list or single)
        actions = payload.get("actions") or payload.get("action")
        if actions is None:
            # allow single action
            if isinstance(payload, dict) and payload.get("part") and payload.get("intent"):
                actions = [payload]
            else:
                return []

        motions_by_param: Dict[str, List[Tuple[float, float]]] = {}
        motions_easing: Dict[str, str] = {}

        for action in actions:
            part_name = action.get("part")
            intent_name = action.get("intent")
            if not part_name or not intent_name:
                continue

            part = self._parts.get(part_name)
            if part is None:
                continue

            part_param_map = part.get("param_map", {}) or {}
            intents = part.get("intents", {}) or {}
            intent = intents.get(intent_name)
            if intent is None:
                continue

            side = action.get("side", part.get("meta", {}).get("default_side", "both"))
            intent_easing = intent.get("easing", easing)
            intensity = float(action.get("intensity", 1.0))
            bias = float(action.get("intensity_bias", 0.0))
            intensity = max(-1.0, min(1.0, intensity + bias))

            # helper to map a param_key (as used in intents) to concrete param_ids
            def resolve_param_ids(param_key: str, side_choice: str) -> List[str]:
                mapping = part_param_map.get(param_key)
                if mapping is None:
                    # assume param_key is already a param_id
                    return [param_key]
                if isinstance(mapping, dict):
                    if side_choice == "left":
                        return [mapping.get("left")]
                    if side_choice == "right":
                        return [mapping.get("right")]
                    # both
                    return [mapping.get("left"), mapping.get("right")]
                # string mapping
                return [mapping]

            # process either params block or sequence
            if "params" in intent:
                params_block = intent.get("params", {}) or {}
                for param_key, spec in params_block.items():
                    duration = float(spec.get("duration", default_duration if default_duration is not None else 0.2)) * duration_scale
                    param_ids = resolve_param_ids(param_key, side)
                    for pid in param_ids:
                        if pid is None:
                            continue
                        # If spec defines an explicit target (scalar or [min,max]), use it.
                        if "target" in spec:
                            t = spec.get("target")
                            # debug: show resolved target spec for tracing
                            pass
                            if isinstance(t, (list, tuple)) and len(t) == 2:
                                lo, hi = float(t[0]), float(t[1])
                                mid = (lo + hi) / 2.0
                                tgt = mid + float(intensity) * (hi - lo) / 2.0
                            else:
                                tgt = float(t)
                        else:
                            b = float(spec.get("bias", 1.0))
                            eff_int = max(-1.0, min(1.0, intensity * b))
                            tgt = self._map_intensity_to_target(pid, eff_int)
                        start = self._neutral_value(pid)
                        # append segments as absolute times: start at 0.0, then at duration
                        segs = motions_by_param.setdefault(pid, [(0.0, start)])
                        segs.append((duration, tgt))
                        motions_easing.setdefault(pid, intent_easing)

            elif "sequence" in intent:
                seq = intent.get("sequence", []) or []
                # accumulate time per param
                times: Dict[str, float] = {}
                for step in seq:
                    step_duration = float(step.get("duration", 0.0)) * duration_scale
                    if "intent" in step:
                        nested = intents.get(step["intent"]) or {}
                        step_params = nested.get("params", {}) or {}
                    else:
                        step_params = step.get("params", {}) or {}

                    for param_key, spec in step_params.items():
                        # if per-param duration specified inside spec, prefer it
                        fallback = step_duration if step_duration > 0 else (default_duration if default_duration is not None else 0.2)
                        d = float(spec.get("duration", fallback))
                        param_ids = resolve_param_ids(param_key, side)
                        for pid in param_ids:
                            if pid is None:
                                continue
                            t0 = times.get(pid, 0.0)
                            # target may be explicit per-step
                            if "target" in spec:
                                t = spec.get("target")
                                if isinstance(t, (list, tuple)) and len(t) == 2:
                                    lo, hi = float(t[0]), float(t[1])
                                    mid = (lo + hi) / 2.0
                                    tgt = mid + float(intensity) * (hi - lo) / 2.0
                                else:
                                    tgt = float(t)
                            else:
                                b = float(spec.get("bias", 1.0))
                                eff_int = max(-1.0, min(1.0, intensity * b))
                                tgt = self._map_intensity_to_target(pid, eff_int)
                            start = self._neutral_value(pid)
                            segs = motions_by_param.setdefault(pid, [(0.0, start)])
                            segs.append((t0 + d, tgt))
                            motions_easing.setdefault(pid, intent_easing)
                            times[pid] = t0 + d

            else:
                # unknown intent shape
                continue

        # convert dict to list of motion specs
        motions: List[Dict[str, Any]] = []
        motions_easing: Dict[str, str] = locals().get('motions_easing', {})
        # Ensure motions_easing dict exists (created while adding segments)
        if 'motions_easing' not in locals():
            motions_easing = {}

        for pid, segs in motions_by_param.items():
            # ensure segments sorted by time
            segs_sorted = sorted(segs, key=lambda x: float(x[0]))
            e = motions_easing.get(pid, easing)
            motions.append({"param_id": pid, "segments": segs_sorted, "easing": e})

        return motions

    # --- Helpers ---
    def _map_intensity_to_target(self, param_id: str, intensity: float) -> float:
        """Map signed intensity [-1,1] to concrete value using ranges.

        Uses midpoint mapping so intensity=0 -> mid, 1->max, -1->min.
        If no range is known, return intensity.
        """
        rng = self._ranges.get(param_id)
        if not rng:
            return float(intensity)
        lo, hi = float(rng[0]), float(rng[1])
        mid = (lo + hi) / 2.0
        return mid + float(intensity) * (hi - lo) / 2.0

    def _neutral_value(self, param_id: str) -> float:
        rng = self._ranges.get(param_id)
        if not rng:
            return 0.0
        lo, hi = float(rng[0]), float(rng[1])
        return (lo + hi) / 2.0


if __name__ == "__main__":
    # smoke test: build from a sample payload
    mapper = BodyMapper()
    sample = {
        "actions": [
            {"part": "eyes", "intent": "blink", "side": "both", "intensity": 1.0},
            {"part": "mouth", "intent": "smile", "intensity": 0.8},
            {"part": "face", "intent": "nod", "intensity": 0.5},
        ]
    }
    motions = mapper.compile_file(Path(__file__).with_name("input.json"))
    print("Generated motions:")
    for m in motions:
        print(m)
