from __future__ import annotations

from pathlib import Path

# Default VTube Studio connection and plugin metadata
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8001
DEFAULT_PLUGIN_NAME = "VTubeController"
DEFAULT_PLUGIN_DEVELOPER = "VTuberDev"

# Default token storage location: vtube_controller/vts/token.json
DEFAULT_TOKEN_PATH = Path(__file__).resolve().parents[1] / "vts" / "token.json"

__all__ = [
	"DEFAULT_HOST",
	"DEFAULT_PORT",
	"DEFAULT_PLUGIN_NAME",
	"DEFAULT_PLUGIN_DEVELOPER",
	"DEFAULT_TOKEN_PATH",
]
