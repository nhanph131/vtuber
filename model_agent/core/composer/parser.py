"""Simple Parser utility for converting raw outputs to JSON and
extracting fields by name (dotted path).

The `Parser` accepts either a `dict` or a `str` containing JSON (or
a Python literal dict). Use `get(path)` with dotted paths to retrieve
nested values, and convenience getters for common fields.
"""
from __future__ import annotations

import json
import ast
from typing import Any, Dict, Optional, Union


class Parser:
	"""Parse a raw structure (JSON string or dict) and provide helpers.

	Example:
		p = Parser(raw_string)
		data = p.to_json()
		text = p.get('actions.speech.text')
	"""

	def __init__(self, raw: Union[str, Dict[str, Any]]):
		self.raw = raw
		self._data: Optional[Dict[str, Any]] = None

	def to_json(self) -> Dict[str, Any]:
		"""Convert the raw input to a Python dict.

		Accepts already-parsed dicts, JSON strings, or Python literal
		dict text (via `ast.literal_eval`). Raises ValueError on failure.
		"""
		if self._data is not None:
			return self._data

		# If already a dict-like payload, try to normalize/unwrap
		if isinstance(self.raw, dict):
			if any(k in self.raw for k in ("actions", "cognition", "meta", "decision")):
				self._data = self.raw
				return self._data

			# Try to find a string field that contains JSON
			def _try_parse_string(s: str) -> Optional[Dict[str, Any]]:
				s2 = s.strip()
				try:
					parsed = json.loads(s2)
					if isinstance(parsed, dict):
						return parsed
					if isinstance(parsed, list):
						return {"value": parsed}
				except Exception:
					pass

				payload = _extract_json_payload(s2)
				if payload is not None:
					try:
						parsed = json.loads(payload)
						if isinstance(parsed, dict):
							return parsed
						if isinstance(parsed, list):
							return {"value": parsed}
					except Exception:
						pass

				try:
					obj = ast.literal_eval(s2)
					if isinstance(obj, dict):
						return obj
				except Exception:
					pass

				return None

			# common candidate keys that may wrap the JSON
			for key in ("text", "output", "content", "response", "message", "result"):
				if key in self.raw and isinstance(self.raw[key], str):
					parsed = _try_parse_string(self.raw[key])
					if parsed is not None:
						self._data = parsed
						return self._data

			# scan all string values in the dict as a last attempt
			for v in self.raw.values():
				if isinstance(v, str):
					parsed = _try_parse_string(v)
					if parsed is not None:
						self._data = parsed
						return self._data

			# fallback: return the dict as-is
			self._data = self.raw
			return self._data

		# If input is a string, attempt to parse
		if isinstance(self.raw, str):
			s = self.raw.strip()
			# If input appears to be the custom OUTPUT SCHEMA text format,
			# try parsing it first (handles the '=== SECTION ===' blocks).
			if ('===' in s and 'OUTPUT SCHEMA' in s) or s.strip().startswith('==='):
				parsed_schema = _parse_output_schema_text(s)
				if parsed_schema is not None:
					self._data = parsed_schema
					return self._data
			# Try JSON first
			try:
				self._data = json.loads(s)
				if not isinstance(self._data, dict):
					raise ValueError("parsed JSON is not a dict")
				return self._data
			except json.JSONDecodeError:
				# Try to extract a JSON substring (object or array) from noisy text
				payload = _extract_json_payload(s)
				if payload is not None:
					try:
						obj = json.loads(payload)
						if not isinstance(obj, dict):
							# allow top-level list as well, but wrap into dict
							self._data = {"value": obj}
							return self._data
						self._data = obj
						return self._data
					except json.JSONDecodeError:
						pass

				# Try Python literal (e.g., single quotes)
				try:
					obj = ast.literal_eval(s)
					if not isinstance(obj, dict):
						raise ValueError("literal parsed value is not a dict")
					self._data = obj
					return self._data
				except Exception as exc:  # noqa: BLE001 - surface parse failure
					raise ValueError("could not parse input as JSON or dict") from exc

		raise ValueError(f"unsupported input type: {type(self.raw)!r}")

	def get(self, path: str, default: Any = None) -> Any:
		"""Get a nested field using a dotted path, returning `default`
		when any key along the path is missing.
		"""
		data = self.to_json()
		if not path:
			return data

		cur: Any = data
		for part in path.split('.'):
			if isinstance(cur, dict) and part in cur:
				cur = cur[part]
			else:
				return default
		return cur

	# Convenience accessors for commonly used fields
	def get_speech_text(self) -> Optional[str]:
		return self.get('actions.speech.text')

	def get_body_actions(self) -> Any:
		# some payloads may place actions under `actions.body.actions`
		return self.get('actions.body.actions', self.get('actions.body'))

	def get_expression(self) -> Any:
		return self.get('actions.expression')

	def get_memory_writes(self) -> Any:
		return self.get('cognition.memory_write', [])

	def get_state_update(self) -> Any:
		return self.get('cognition.state_update', {})

	def get_meta(self) -> Any:
		return self.get('meta', {})


__all__ = ['Parser']


def _extract_json_payload(s: str) -> Optional[str]:
    """Find and return the first JSON object or array substring within `s`.

    This scans for the first '{' or '[' and returns the substring from
    that position up to the matching closing brace, taking care to
    skip braces that appear inside JSON strings.
    Returns None if no balanced payload is found.
    """
    start_idx = None
    for i, ch in enumerate(s):
        if ch == '{' or ch == '[':
            start_idx = i
            open_ch = ch
            break
    if start_idx is None: 
        return None

    pairs = {'{': '}', '[': ']'}
    close_ch = pairs[open_ch]
    depth = 0
    in_string = False
    string_quote = None
    escape = False

    for i in range(start_idx, len(s)):
        ch = s[i]
        if escape:
            escape = False
            continue

        if ch == '\\':
            if in_string:
                escape = True
            continue

        if in_string:
            if ch == string_quote:
                in_string = False
                string_quote = None
            continue

        if ch == '"' or ch == "'":
            in_string = True
            string_quote = ch
            continue

        if ch == open_ch:
            depth += 1
            continue

        if ch == close_ch:
            depth -= 1
            if depth == 0:
                return s[start_idx:i + 1]

    return None


def _parse_output_schema_text(s: str) -> Optional[Dict[str, Any]]:
	import re

	lines = s.splitlines()
	section_re = re.compile(r'^\s*={3,}\s*(?P<section>[^=]+?)\s*={3,}\s*$')

	data: Dict[str, Any] = {}

	i = 0
	n = len(lines)
	while i < n:
		m = section_re.match(lines[i])
		if not m:
			i += 1
			continue

		section = m.group('section').strip().upper()
		i += 1
		block_lines: list[str] = []
		while i < n and not section_re.match(lines[i]):
			block_lines.append(lines[i])
			i += 1

		block = _parse_block(block_lines)

		if section == 'DECISION':
			data['decision'] = block
		elif section == 'SPEECH':
			data.setdefault('actions', {})['speech'] = block
		elif section == 'BODY':
			# normalize: if block used 'items' for the list of parts, move to 'actions'
			if 'items' in block and 'actions' not in block:
				block['actions'] = block.pop('items')
			data.setdefault('actions', {})['body'] = block
		elif section == 'EXPRESSION':
			data.setdefault('actions', {})['expression'] = block
		elif section == 'COGNITION':
			cog = {}
			if 'memory' in block:
				cog['memory_write'] = block.get('memory', [])
			if 'state_update' in block:
				su = block.get('state_update')
				if isinstance(su, list):
					merged = {}
					for it in su:
						if isinstance(it, dict) and len(it) == 1:
							k, v = next(iter(it.items()))
							merged[k] = v
					cog['state_update'] = merged
				else:
					cog['state_update'] = su
			if 'goal_add' in block:
				cog['goal_update'] = block.get('goal_add')
			data['cognition'] = cog
		elif section == 'META':
			data['meta'] = block
		else:
			data[section.lower()] = block

	return data or None


def _parse_block(lines: list[str]) -> Dict[str, Any]:
	result: Dict[str, Any] = {}

	def parse_scalar(val: str) -> Any:
		if val is None:
			return None
		v = val.strip()
		if v == '':
			return ''
		if v.lower() in ('true', 'false'):
			return v.lower() == 'true'
		try:
			if '.' in v:
				return float(v)
			return int(v)
		except Exception:
			pass
		if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
			return v[1:-1]
		return v

	i = 0
	n = len(lines)
	while i < n:
		raw = lines[i]
		if not raw.strip():
			i += 1
			continue

		stripped = raw.lstrip()
		indent = len(raw) - len(stripped)

		if stripped.startswith('- '):
			item_text = stripped[2:]
			list_key = None
			for k in reversed(list(result.keys())):
				if result.get(k) == [] or result.get(k) is None:
					list_key = k
					break
			if list_key is None:
				list_key = 'items'
				result.setdefault(list_key, [])

			if ':' in item_text:
				k, v = item_text.split(':', 1)
				item = {k.strip(): parse_scalar(v)}
			else:
				item = parse_scalar(item_text)

			j = i + 1
			while j < n:
				nxt = lines[j]
				if not nxt.strip():
					j += 1
					continue
				nxt_stripped = nxt.lstrip()
				nxt_indent = len(nxt) - len(nxt_stripped)
				if nxt_indent <= indent:
					break
				if ':' in nxt_stripped:
					subk, subv = nxt_stripped.split(':', 1)
					if isinstance(item, dict):
						item[subk.strip()] = parse_scalar(subv)
				j += 1

			result.setdefault(list_key, []).append(item)
			i = j
			continue

		if ':' in stripped:
			key, val = stripped.split(':', 1)
			key = key.strip()
			val = val.rstrip()
			if val.strip() == '':
				j = i + 1
				# If the following non-empty lines start with '- ', treat as a list
				k = j
				while k < n and not lines[k].strip():
					k += 1
				if k < n and lines[k].lstrip().startswith('- '):
					items: list[Any] = []
					kk = k
					while kk < n:
						nxt = lines[kk]
						if not nxt.strip():
							kk += 1
							continue
						nxt_stripped = nxt.lstrip()
						if not nxt_stripped.startswith('- '):
							break
						item_text = nxt_stripped[2:]
						if ':' in item_text:
							ik, iv = item_text.split(':', 1)
							item: Any = {ik.strip(): parse_scalar(iv)}
						else:
							item = parse_scalar(item_text)

						m = kk + 1
						item_indent = len(nxt) - len(nxt_stripped)
						while m < n:
							next_line = lines[m]
							if not next_line.strip():
								m += 1
								continue
							next_stripped = next_line.lstrip()
							next_indent = len(next_line) - len(next_stripped)
							if next_indent <= item_indent:
								break
							if ':' in next_stripped and isinstance(item, dict):
								subk, subv = next_stripped.split(':', 1)
								item[subk.strip()] = parse_scalar(subv)
							m += 1

						items.append(item)
						kk = m
					result[key] = items
					i = kk
					continue
				# otherwise collect indented text as a multiline string
				parts: list[str] = []
				while j < n:
					nxt = lines[j]
					if not nxt.strip():
						j += 1
						continue
					nxt_stripped = nxt.lstrip()
					nxt_indent = len(nxt) - len(nxt_stripped)
					if nxt_indent == 0:
						break
					parts.append(nxt_stripped)
					j += 1
				result[key] = '\n'.join(parts).rstrip()
				i = j
				continue
			else:
				result[key] = parse_scalar(val)
				i += 1
				continue

		i += 1

	return result


if __name__ == '__main__':
		# Sample input taken from the user's message for quick testing
		sample_input = '''
		jaljs sjdlk
		----------------------------------------
		OUTPUT SCHEMA (MANDATORY)
		----------------------------------------

		=== DECISION ===
		should_respond: true
		urgency: 0.7
		trigger: user_input
		reason: User provided direct input.

		=== SPEECH ===
		enabled: true
		language: en
		text: I'm not sure what to make of your request.
		pace: 1.2
		volume: 0.8

		=== BODY ===
		action: eyes | brows | mouth | face
		- part: eyes
		intent: raise_brows
		side: none
		intensity: 0.4
		- part: mouth
		intent: neutral
		side: none
		intensity: 1.0
		- part: face
		intent: tilt_left
		side: none
		intensity: 0.5

		=== EXPRESSION ===
		emotion:
		- name: confused
		weight: 0.8
		- name: uncertain
		weight: 0.2

		duration_scale: 1.5

		=== COGNITION ===
		memory:
		- content: User expressed a disturbing message.
			type: emotional
			source: user
			importance: 1.0
			stance: negative
			confidence: 0.8

		state_update:
		- valence: -0.9
		- certainty: -0.05
		- affinity: -0.3

		goal_add:
		- type: social
			description: Improve interaction with user.
			priority: 1
			persistence: 0.5

		=== META ===
		style: natural
		confidence: 0.6
		self_reference: true
		restricted_content: false
		sdsdsd

        '''

		p = Parser(sample_input)
		try:
				data = p.to_json()
		except ValueError as e:
				print('Failed to parse sample input:', e)
		else:
				import json as _json

				print('Parsed JSON (pretty):')
				print(_json.dumps(data, indent=2, ensure_ascii=False))
				print('\nExtracted fields:')
				print('- speech.text:', p.get_speech_text())
				print('- body.actions:', p.get_body_actions())
				print('- expression:', p.get_expression())
				print('- cognition.memory_write:', p.get_memory_writes())
				print('- cognition.state_update:', p.get_state_update())
				print('- meta:', p.get_meta())

