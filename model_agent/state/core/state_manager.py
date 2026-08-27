from __future__ import annotations
from pathlib import Path
from typing import Any, Dict, Optional
import json
import datetime

try:
    import yaml
except Exception:
    yaml = None

from ..model.state import State


class StateManager:
    """Synchronous helper for state lifecycle & rule application."""

    def __init__(
        self,
        policy_path: Optional[Path | str] = None,
        state_init_path: Optional[Path | str] = None,
        data_dir: Optional[Path | str] = None,
    ):
        base_dir = Path(__file__).resolve().parents[1]

        self.data_dir = Path(data_dir) if data_dir else base_dir / "__data__"
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.policy_path = (
            Path(policy_path)
            if policy_path
            else self.data_dir / "policy.yaml"
        )

        self.state_init_path = (
            Path(state_init_path)
            if state_init_path
            else self.data_dir / "state_init.json"
        )

        self.state_snapshot_path = self.data_dir / "state_snapshot.json"
        self.state_log_path = self.data_dir / "state_log.jsonl"

        self._policy = self._load_policy()
        self._inertia: Dict[str, float] = self._policy.get("inertia", {})
        self._decay: Dict[str, float] = self._policy.get("decay", {})

        self.current_state: State = self.load_state()


    # ==========================================================
    # State persistence
    # ==========================================================

    def load_state(self) -> State:
        """Load initial state from JSON file."""
        if not self.state_init_path.exists():
            raise FileNotFoundError(
                f"State init file not found: {self.state_init_path}"
            )

        with self.state_snapshot_path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            raise ValueError("state_init.json must be a JSON object")

        return State.from_dict(data)

    def save_state_snapshot(self, state: Optional[State] = None) -> Path:
        """Save current or provided state to snapshot + append JSONL log."""
        if state is None:
            state = self.current_state

        with self.state_snapshot_path.open("w", encoding="utf-8") as f:
            json.dump(state.to_dict(), f, indent=2, ensure_ascii=False)

        entry = {
            "timestamp": datetime.datetime.now().isoformat(
                sep=" ", timespec="seconds"
            ),
            "state": state.to_dict(),
        }

        with self.state_log_path.open("a", encoding="utf-8") as lf:
            lf.write(json.dumps(entry, ensure_ascii=False))
            lf.write("\n")

        return self.state_snapshot_path

    def save_state(self, state: Optional[State] = None) -> Path:
        """Alias for save_state_snapshot."""
        return self.save_state_snapshot(state)


    # ==========================================================
    # Policy handling
    # ==========================================================

    def _load_policy(self) -> Dict[str, Any]:
        if not self.policy_path.exists():
            return {}

        text = self.policy_path.read_text(encoding="utf-8")

        if yaml is not None:
            try:
                loaded = yaml.safe_load(text)
                if isinstance(loaded, dict):
                    return loaded
            except Exception:
                pass

        # fallback minimal parser
        result: Dict[str, Dict[str, float]] = {}
        current: Optional[str] = None

        for raw in text.splitlines():
            line = raw.split("#", 1)[0].rstrip()
            if not line.strip():
                continue

            if not line.startswith(" ") and line.endswith(":"):
                current = line[:-1].strip()
                result[current] = {}
                continue

            if current and (line.startswith("  ") or line.startswith("\t")):
                parts = line.strip().split(":", 1)
                if len(parts) != 2:
                    continue

                key, val = parts
                val = val.strip().lstrip("+")
                try:
                    result[current][key.strip()] = float(val.strip("\"'"))
                except Exception:
                    continue

        return result


    # ==========================================================
    # Decay logic
    # ==========================================================

    def apply_decay(self, hours: float = 1.0) -> Dict[str, float]:
        """Apply decay rules and mutate state."""
        deltas: Dict[str, float] = {}
        
        for field, decay_rate in self._decay.items():
            if not hasattr(self.current_state, field):
                continue

            inertia = float(self._inertia.get(field, 0.5))
            change = -float(decay_rate) * hours * (1.0 - inertia)
            if change == 0:
                continue

            old = getattr(self.current_state, field)
            self.current_state.update_from_dict({field: old + change})
            deltas[field] = getattr(self.current_state, field) - old

        return deltas

    def apply_decay_seconds(self, seconds: float) -> Dict[str, float]:
        """Apply decay in seconds."""
        return self.apply_decay(hours=seconds / 3600.0)

    def simulate_decay(self, hours: float = 1.0) -> Dict[str, float]:
        """Simulate decay without mutating self.current_state."""
        deltas: Dict[str, float] = {}
        base = self.current_state.to_dict()

        for field, decay_rate in self._decay.items():
            if field not in base:
                continue

            inertia = float(self._inertia.get(field, 0.5))
            change = -float(decay_rate) * hours * (1.0 - inertia)
            if change == 0:
                continue

            temp = self.current_state.from_dict(base)
            temp.update_from_dict({field: base[field] + change})
            deltas[field] = getattr(temp, field) - base[field]
        return deltas

    def update_state(self, data: Dict[str, Any]) -> None:
        self.current_state.update_from_dict(data=data)

    def compress_to_prompt(self) -> str:
        """
        Compress internal numeric self.current_state into a human-like textual summary
        for prompt injection.
        """

        def level(v: float, low=0.3, high=0.7):
            if v < low:
                return "low"
            if v > high:
                return "high"
            return "moderate"

        def signed_level(v: float):
            if v < -0.3:
                return "negative"
            if v > 0.3:
                return "positive"
            return "neutral"

        lines = []

        # Mood & emotion
        lines.append(
            f"Mood: {signed_level(self.current_state.valence)}, "
            f"arousal is {level(self.current_state.arousal)}."
        )

        # Cognitive / energy
        lines.append(
            f"Energy level is {level(self.current_state.energy_level)}, "
            f"focus is {level(self.current_state.focus_level)}."
        )

        # Stress & fatigue
        load = max(self.current_state.stress, self.current_state.fatigue)
        lines.append(
            f"Mental load is {level(load)} "
            f"(stress {level(self.current_state.stress)}, fatigue {level(self.current_state.fatigue)})."
        )

        # Social stance
        lines.append(
            f"Social stance: politeness {level(self.current_state.politeness)}, "
            f"empathy {level(self.current_state.empathy)}, "
            f"assertiveness {level(self.current_state.assertiveness)}."
        )

        # Context
        lines.append(
            f"Context: time is {self.current_state.time_of_day}, "
            f"interaction mode is {self.current_state.interaction_mode}."
        )

        return "\n".join(lines)


if __name__ == "__main__":
    sm = StateManager()
    sp = sm.apply_decay_seconds(3600)
    print(sp)
    print(sm.current_state)