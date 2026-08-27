from __future__ import annotations

import asyncio
import json
import logging
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

import websockets

# Defaults moved to central config
# Support both imports when running from repo root or inside vtube_controller
try:
	from vtube_controller.config.config import (
		DEFAULT_HOST,
		DEFAULT_PORT,
		DEFAULT_PLUGIN_NAME,
		DEFAULT_PLUGIN_DEVELOPER,
		DEFAULT_TOKEN_PATH,
	)
except Exception:  # fallback for running inside vtube_controller
	from config.config import (
		DEFAULT_HOST,
		DEFAULT_PORT,
		DEFAULT_PLUGIN_NAME,
		DEFAULT_PLUGIN_DEVELOPER,
		DEFAULT_TOKEN_PATH,
	)


class vts:
	"""
	Async VTube Studio client: connect/auth/send/token management using asyncio.
	"""

	def __init__(
		self,
		host: str = DEFAULT_HOST,
		port: int = DEFAULT_PORT,
		plugin_name: str = DEFAULT_PLUGIN_NAME,
		plugin_developer: str = DEFAULT_PLUGIN_DEVELOPER,
		token_path: Optional[Path] = DEFAULT_TOKEN_PATH,
		logger: Optional[logging.Logger] = None,
	) -> None:
		self.url = f"ws://{host}:{port}"
		self.plugin_name = plugin_name
		self.plugin_developer = plugin_developer
		self.token_path = token_path or Path(__file__).resolve().parent / "token.json"
		self.log = logger or logging.getLogger(__name__)

		self._ws: Optional[websockets.WebSocketClientProtocol] = None
		self._recv_task: Optional[asyncio.Task] = None
		self._connected = False

		# requestID -> Future
		self._pending: Dict[str, asyncio.Future] = {}

		# Cached authentication token
		self._auth_token: Optional[str] = None

	@property
	def is_connected(self) -> bool:
		return self._connected and self._ws is not None

	async def connect(self, timeout: float = 5.0) -> None:
		if self._ws is not None:
			return
		try:
			self._ws = await asyncio.wait_for(websockets.connect(self.url), timeout=timeout)
			self._connected = True
			self.log.info("Connected to VTube Studio at %s", self.url)
			self._recv_task = asyncio.create_task(self._recv_loop())
		except Exception as e:
			raise RuntimeError(f"Failed to connect to VTube Studio at {self.url}: {e}")

	async def connect_and_auth(self, timeout: float = 5.0, token_timeout: float = 60.0) -> None:
		await self.connect(timeout=timeout)

		async def _request_token() -> Dict[str, Any]:
			return await self._send(
				"AuthenticationTokenRequest",
				data={
					"pluginName": self.plugin_name,
					"pluginDeveloper": self.plugin_developer,
				},
				wait=True,
				timeout=token_timeout,
			)

		# Try load stored token
		self._load_token()
		if not self._auth_token:
			self.log.info("Requesting VTube Studio auth token — accept the prompt in VTS…")
			token_resp = await _request_token()
			self._auth_token = token_resp.get("authenticationToken")
			if not self._auth_token:
				raise RuntimeError("No authenticationToken received from VTube Studio.")
			self._save_token()

		async def _do_auth() -> Dict[str, Any]:
			return await self._send(
				"AuthenticationRequest",
				data={
					"pluginName": self.plugin_name,
					"pluginDeveloper": self.plugin_developer,
					"authenticationToken": self._auth_token,
				},
				wait=True,
				timeout=timeout,
			)

		auth_resp: Dict[str, Any] = {}
		try:
			auth_resp = await _do_auth()
		except Exception as e:
			self.log.warning("Auth failed with saved token (%s). Requesting new token…", e)
			token_resp = await _request_token()
			self._auth_token = token_resp.get("authenticationToken")
			self._save_token()
			auth_resp = await _do_auth()

		if not auth_resp or not auth_resp.get("authenticated", False):
			token_resp = await _request_token()
			self._auth_token = token_resp.get("authenticationToken")
			self._save_token()
			auth_resp = await _do_auth()
			if not auth_resp or not auth_resp.get("authenticated", False):
				raise RuntimeError("VTube Studio authentication failed.")

	async def close(self) -> None:
		try:
			if self._recv_task:
				self._recv_task.cancel()
			if self._ws is not None:
				await self._ws.close()
		finally:
			self._ws = None
			self._recv_task = None
			self._connected = False

	async def _recv_loop(self) -> None:
		assert self._ws is not None
		try:
			async for message in self._ws:
				try:
					data = json.loads(message)
				except Exception:
					self.log.debug("Non-JSON message: %r", message)
					continue

				req_id = data.get("requestID") or data.get("requestId")
				if req_id and req_id in self._pending:
					fut = self._pending.pop(req_id)
					if not fut.done():
						fut.set_result(data)
		except asyncio.CancelledError:
			pass
		except Exception as e:
			self.log.error("Receive loop error: %s", e)

	async def _send(
		self,
		message_type: str,
		data: Optional[Dict[str, Any]] = None,
		*,
		wait: bool = True,
		timeout: float = 5.0,
	) -> Dict[str, Any]:
		if not self.is_connected or self._ws is None:
			raise RuntimeError("WebSocket is not connected")

		req_id = str(uuid.uuid4())
		payload = {
			"apiName": "VTubeStudioPublicAPI",
			"apiVersion": "1.0",
			"requestID": req_id,
			"messageType": message_type,
		}
		if data is not None:
			payload["data"] = data

		# print("=== VTS SEND ===")
		# print(json.dumps(payload, indent=2))
		# print("================")

		fut: asyncio.Future = asyncio.get_event_loop().create_future()
		self._pending[req_id] = fut

		await self._ws.send(json.dumps(payload))

		if not wait:
			return {}

		try:
			resp_full = await asyncio.wait_for(fut, timeout=timeout)
		except asyncio.TimeoutError:
			self._pending.pop(req_id, None)
			raise TimeoutError(f"Timed out waiting for response to {message_type}")

		if not resp_full:
			return {}

		if resp_full.get("messageType") == "APIError":
			data_obj = resp_full.get("data", {})
			raise RuntimeError(
				f"VTS APIError {data_obj.get('errorID')}: {data_obj.get('message')}"
			)

		return resp_full.get("data", resp_full)

	# --- Token helpers ------------------------------------------------------------
	def _load_token(self) -> None:
		if self._auth_token:
			return
		try:
			if self.token_path.exists():
				data = json.loads(self.token_path.read_text(encoding="utf-8"))
				token = data.get("authenticationToken") or data.get("token")
				if token:
					self._auth_token = token
				pn = data.get("pluginName")
				pd = data.get("pluginDeveloper")
				if pn and pd:
					if pn != self.plugin_name or pd != self.plugin_developer:
						self.log.info(
							"Using saved token identity pluginName=%s, pluginDeveloper=%s",
							pn,
							pd,
						)
						self.plugin_name = pn
						self.plugin_developer = pd
		except Exception as e:
			self.log.warning("Failed to load token from %s: %s", self.token_path, e)

	def _save_token(self) -> None:
		if not self._auth_token:
			return
		try:
			payload = {
				"authenticationToken": self._auth_token,
				"pluginName": self.plugin_name,
				"pluginDeveloper": self.plugin_developer,
			}
			self.token_path.write_text(
				json.dumps(payload, ensure_ascii=False, indent=2),
				encoding="utf-8",
			)
		except Exception as e:
			self.log.warning("Failed to save token to %s: %s", self.token_path, e)


def _default_logger() -> logging.Logger:
	logger = logging.getLogger("vtube_controller.vts.vts")
	if not logger.handlers:
		handler = logging.StreamHandler()
		formatter = logging.Formatter("[%(levelname)s] %(message)s")
		handler.setFormatter(formatter)
		logger.addHandler(handler)
		logger.setLevel(logging.INFO)
	return logger


VTS = vts  # alias for conventional class naming

