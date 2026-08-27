from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml


@dataclass
class EmotionSpec:
	name: str
	duration: float
	params: Dict[str, float]


class EmotionMapper:
	"""
	Đọc expression.yaml, blend nhiều emotion theo weight và trả về danh sách
	motions cho MotionDriver.

	Input dự kiến:
	{
		"emotions": [
			{"name": "happy", "weight": 0.7},
			{"name": "sad", "weight": 0.3},
		],
		"duration_scale": 1.1  # tuỳ chọn, mặc định 1.0
	}
	"""

	def __init__(self, expression_path: str | Path):
		self.expression_path = Path(expression_path)
		self._emotions: Dict[str, EmotionSpec] = {}
		self._load_expression_file()

	# Public API
	def build_motions(
		self,
		payload: Dict,
		*,
		default_duration: Optional[float] = None,
		easing: str = "linear",
	) -> List[Dict]:
		"""
		Parse input, blend params, scale duration, và trả về motions:
		[
			{
				"param_id": "MouthOpen",
				"segments": [(0.0, 0.5), (duration, 0.5)],
				"easing": "linear",
			},
			...
		]
		"""

		emotion_weights = self._parse_emotion_weights(payload.get("emotions"))
		if not emotion_weights:
			return []

		duration_scale = float(payload.get("duration_scale", 1.0))
		duration = self._blend_duration(emotion_weights, default_duration)
		duration = max(duration * duration_scale, 1e-3)

		blended_params = self._blend_params(emotion_weights)

		motions: List[Dict] = []
		for pid, value in blended_params.items():
			motions.append(
				{
					"param_id": pid,
					"segments": [(0.0, 0.0), (duration, value)],
					"easing": easing,
				}
			)

		return motions

	def compile_file(
		self,
		input_path: Path | str,
		*,
		default_duration: Optional[float] = None,
		easing: str = "linear",
	) -> List[Dict]:
		"""Load a json payload from file and build motions."""
		path = Path(input_path)
		with path.open("r", encoding="utf-8") as f:
			payload = json.load(f)
		return self.build_motions(payload, default_duration=default_duration, easing=easing)

	def compile_payload(
		self,
		payload: Dict,
		*,
		default_duration: Optional[float] = None,
		easing: str = "linear",
	) -> List[Dict]:
		"""Build motions directly from a payload dict (no file I/O)."""
		return self.build_motions(payload, default_duration=default_duration, easing=easing)

	# Internal helpers
	def _load_expression_file(self) -> None:
		if not self.expression_path.exists():
			raise FileNotFoundError(f"Expression file not found: {self.expression_path}")

		with self.expression_path.open("r", encoding="utf-8") as f:
			data = yaml.safe_load(f) or {}

		for name, spec in data.items():
			if not isinstance(spec, dict):
				continue
			duration = float(spec.get("duration", 0.5))
			params = spec.get("params", {}) or {}
			self._emotions[name] = EmotionSpec(name=name, duration=duration, params=params)

	def _parse_emotion_weights(self, items) -> Dict[str, float]:
		if not items:
			return {}

		weights: Dict[str, float] = {}
		for item in items:
			if not isinstance(item, dict):
				continue
			name = item.get("name")
			weight = float(item.get("weight", 0.0))
			if not name or weight <= 0:
				continue
			if name not in self._emotions:
				continue
			weights[name] = weights.get(name, 0.0) + weight

		total = sum(weights.values())
		if total <= 0:
			return {}

		return {k: v / total for k, v in weights.items()}

	def _blend_duration(self, weights: Dict[str, float], default_duration: Optional[float]) -> float:
		if default_duration is not None:
			return float(default_duration)

		accum = 0.0
		for name, weight in weights.items():
			accum += self._emotions[name].duration * weight
		return accum if accum > 0 else 0.5

	def _blend_params(self, weights: Dict[str, float]) -> Dict[str, float]:
		blended: Dict[str, float] = {}
		for name, weight in weights.items():
			params = self._emotions[name].params
			for pid, value in params.items():
				blended[pid] = blended.get(pid, 0.0) + float(value) * weight
		return blended


__all__ = ["EmotionMapper", "EmotionSpec"]


if __name__ == "__main__":
	# Simple smoke test
	expr_path = Path(__file__).with_name("expression.yaml")
	mapper = EmotionMapper(expr_path)

	sample_payload = {
		"emotions": [
			{"name": "happy", "weight": 0.7},
			{"name": "sad", "weight": 0.3},
		],
		"duration_scale": 1.0,
	}

	motions = mapper.build_motions(sample_payload)
	print("Loaded presets:", list(mapper._emotions.keys()))
	print("Sample payload:", sample_payload)
	print("Motions output:")
	for m in motions:
		print(m)
