from dataclasses import dataclass, asdict
from typing import ClassVar, Dict, List, Any
import json
from pathlib import Path
import datetime


def _clamp(value: float, minimum: float, maximum: float) -> float:
	if value is None:
		return minimum
	try:
		v = float(value)
	except (TypeError, ValueError):
		raise ValueError(f"Value {value!r} is not a number")
	if v < minimum:
		return minimum
	if v > maximum:
		return maximum
	return v


@dataclass
class State:
	"""Runtime state object generated from state_define.yaml.

	Fields have simple validation and clamping based on the YAML schema.
	"""

	# Range definitions: (min, max)
	_RANGES: ClassVar[Dict[str, tuple]] = {
		"focus_level": (0.0, 1.0),
		"certainty": (0.0, 1.0),
		"curiosity": (0.0, 1.0),
		"valence": (-1.0, 1.0),
		"arousal": (0.0, 1.0),
		"affinity": (0.0, 1.0),
		"stress": (0.0, 1.0),
		"fatigue": (0.0, 1.0),
		"politeness": (0.0, 1.0),
		"assertiveness": (0.0, 1.0),
		"empathy": (0.0, 1.0),
		"response_latency_ms": (200, 2000),
		"energy_level": (0.0, 1.0),
		"environment_noise": (0.0, 1.0),
	}

	# Enum definitions
	_ENUMS: ClassVar[Dict[str, List[str]]] = {
		"time_of_day": ["early_morning", "morning", "afternoon", "evening", "night"],
		"interaction_mode": ["idle", "chat", "listen"],
	}

	# Numeric ranges
	focus_level: float = 0.0
	certainty: float = 0.0
	curiosity: float = 0.0
	valence: float = -1.0
	arousal: float = 0.0
	affinity: float = 0.0
	stress: float = 0.0
	fatigue: float = 0.0
	politeness: float = 0.0
	assertiveness: float = 0.0
	empathy: float = 0.0

	# Response latency (ms)
	response_latency_ms: int = 200

	# Enums
	time_of_day: str = "early_morning"
	interaction_mode: str = "idle"

	# Misc
	energy_level: float = 0.0
	environment_noise: float = 0.0
	last_interaction: float = 0.0

	def __post_init__(self) -> None:
		# Clamp ranges
		for name, (mn, mx) in self._RANGES.items():
			if hasattr(self, name):
				val = getattr(self, name)
				clamped = _clamp(val, mn, mx)
				# ensure integer for response_latency_ms
				if name == "response_latency_ms":
					clamped = int(clamped)
				setattr(self, name, clamped)

		# Validate enums
		for name, options in self._ENUMS.items():
			if hasattr(self, name):
				val = getattr(self, name)
				if val not in options:
					raise ValueError(f"Invalid value for {name}: {val!r}. Must be one of {options}")

		# last_interaction should be numeric
		try:
			self.last_interaction = float(self.last_interaction)
		except (TypeError, ValueError):
			raise ValueError("last_interaction must be a number")

	def clamp(self) -> None:
		"""Re-apply clamping/validation to the current state."""
		self.__post_init__()

	def to_dict(self) -> Dict[str, Any]:
		"""Serialize to a plain dict."""
		return asdict(self)

	@classmethod
	def from_dict(cls, data: Dict[str, Any]) -> "State":
		"""Construct a State from a dict, ignoring unknown keys."""
		init_args: Dict[str, Any] = {}
		for field_name in list(cls.__dataclass_fields__.keys()):
			if field_name in data:
				init_args[field_name] = data[field_name]
		return cls(**init_args)

	def update_from_dict(self, data: Dict[str, Any]) -> None:
		"""Update fields from a dict and re-validate."""
		for k, v in data.items():
			if k in self.__dataclass_fields__:
				setattr(self, k, v)
		self.clamp()

	def compress_to_prompt(self) -> str:
		"""
		Compress internal numeric state into a human-like textual summary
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
			f"Mood: {signed_level(self.valence)}, "
			f"arousal is {level(self.arousal)}."
		)

		# Cognitive / energy
		lines.append(
			f"Energy level is {level(self.energy_level)}, "
			f"focus is {level(self.focus_level)}."
		)

		# Stress & fatigue
		load = max(self.stress, self.fatigue)
		lines.append(
			f"Mental load is {level(load)} "
			f"(stress {level(self.stress)}, fatigue {level(self.fatigue)})."
		)

		# Social stance
		lines.append(
			f"Social stance: politeness {level(self.politeness)}, "
			f"empathy {level(self.empathy)}, "
			f"assertiveness {level(self.assertiveness)}."
		)

		# Context
		lines.append(
			f"Context: time is {self.time_of_day}, "
			f"interaction mode is {self.interaction_mode}."
		)

		return "\n".join(lines)

