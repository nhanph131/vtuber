from __future__ import annotations

from typing import Any, Optional

from pathlib import Path
import sys
import yaml

# Ensure package imports work when running this file as a script
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from model_agent.vtube_controller.expression.expression_controller import ExpressionController
from model_agent.vtube_controller.body.body_controller import BodyController
from model_agent.vtube_controller.viseme.viseme_controller import VisemeController
from model_agent.vtube_controller.presets.preset_controller import PresetController

from model_agent.vtube_controller.vts.vts import VTS as _VTS
from model_agent.vtube_controller.vts.vts_request import VTSRequest as _VTSRequest
from model_agent.vtube_controller.driver.param_driver import ParamDriver as _ParamDriver
from model_agent.vtube_controller.driver.motion_driver import MotionDriver as _MotionDriver
import asyncio


class VTubeOrchestrator:
    """High-level orchestrator that composes module controllers.

    Instantiate with a `motion_driver` (e.g., MotionDriver) and then use
    the methods below to start/stop controllers or trigger motions directly.
    """

    def __init__(
        self,
        motion_driver: Any,
        *,
        presets_dir: Optional[Path | str] = None,
        viseme_loader: Optional[Any] = None,
        expression_yaml: Optional[Path | str] = None,
        body_yaml: Optional[Path | str] = None,
    ) -> None:
        if motion_driver is None:
            raise ValueError("motion_driver is required; use create_with_event_loop() to build one")

        self.motion = motion_driver

        self.expression = ExpressionController(self.motion, expression_yaml=expression_yaml)
        self.body = BodyController(self.motion, body_yaml=body_yaml)
        self.viseme = VisemeController(self.motion, viseme_loader=viseme_loader)
        self.presets = PresetController(self.motion, presets_dir=Path(presets_dir) if presets_dir else None)

    @classmethod
    async def create_with_event_loop(
        cls,
        *,
        auto_connect: bool = True,
        presets_dir: Optional[Path | str] = None,
        viseme_loader: Optional[Any] = None,
        expression_yaml: Optional[Path | str] = None,
        body_yaml: Optional[Path | str] = None,
    ) -> "VTubeOrchestrator":
        """Async constructor that mirrors `test_client.main` behavior:

        - Constructs a `VTS` client and `VTSRequest`
        - Optionally `connect_and_auth()`s (awaitable)
        - Creates `ParamDriver`, starts it on the current asyncio loop
        - Wraps in `MotionDriver` and returns an orchestrator wired to it
        """
        vts_client = _VTS()
        vts_req = _VTSRequest(vts_client) 

        if auto_connect:
            await vts_client.connect_and_auth()

        param_drv = _ParamDriver(vts_req)
        param_drv.start()

        motion = _MotionDriver(param_drv)
        # build orchestrator with explicit motion driver (caller manages lifecycle)
        orch = cls(motion_driver=motion, presets_dir=presets_dir, viseme_loader=viseme_loader, expression_yaml=expression_yaml, body_yaml=body_yaml)
        # expose underlying pieces so caller can manage shutdown
        orch._param_driver = param_drv
        orch._vts_client = vts_client
        return orch

    # Expression
    def expression_start(self, input_json: dict) -> None:
        """Start one-shot expression from an in-memory payload dict."""
        self.expression.start_payload(input_json)

    def expression_start_loop(self, input_json: dict, *, interval: float = 2.0) -> None:
        """Start expression loop from an in-memory payload dict."""
        self.expression.start_loop_payload(input_json, interval=interval)

    def expression_stop(self) -> None:
        self.expression.stop()

    # Body
    def body_start(self, input_json: dict) -> None:
        """Start one-shot body actions from an in-memory payload dict."""
        self.body.start_payload(input_json)

    def body_start_loop(self, input_json: dict, *, interval: float = 2.0) -> None:
        """Start body loop from an in-memory payload dict."""
        self.body.start_loop_payload(input_json, interval=interval)

    def body_stop(self) -> None:
        self.body.stop()

    # Viseme
    def viseme_start(self, input_json: dict) -> None:
        """Start one-shot viseme processing from an in-memory payload (list/dict)."""
        self.viseme.start_payload(input_json)

    def viseme_stop(self) -> None:
        self.viseme.stop()

    # Presets
    def presets_start(self, name: str = "sleepy") -> None:
        self.presets.start(name)

    def presets_change(self, name: str) -> None:
        self.presets.change(name)

    def presets_stop(self) -> None:
        self.presets.stop()

    # Direct trigger
    def trigger_motions(self, motions: list, *, priority: int = 0, source: Optional[str] = None) -> None:
        self.motion.trigger_motion(motions, priority=priority, source=source)

    def process_payload(self, payload: dict) -> dict:
        """Process a JSON-like payload and dispatch to body/expression/viseme.

        The payload should follow the structure in `__data__/input_schema.json`:
        top-level keys `body`, `expression`, `viseme`.

        This method extracts those keys (if present), calls the corresponding
        start handlers (`body_start`, `expression_start`, `viseme_start`) and
        returns a dict with the extracted parts for caller inspection.
        """
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dict-like JSON object")

        extracted: dict = {}

        # Body: call controller start directly with in-memory payload
        if "body" in payload:
            b = payload["body"]
            extracted["body"] = b
            try:
                self.body_start(b)
            except Exception:
                pass

        # Expression
        if "expression" in payload:
            e = payload["expression"]
            extracted["expression"] = e
            try:
                self.expression_start(e)
            except Exception:
                pass

        # Viseme
        if "viseme" in payload:
            v = payload["viseme"]
            extracted["viseme"] = v
            try:
                self.viseme_start(v)
            except Exception:
                pass

    def is_connected(self) -> bool:
        """Return True if the internal VTS client is connected (only when orchestrator created it)."""
        # simplified orchestrator has no internal VTS client
        return False

    def wait_until_connected(self, timeout: float = 5.0) -> bool:
        """Block (poll) until VTS client reports connected or timeout. Returns connected state."""
        # no-op in simplified orchestrator
        return False

    def send_test_param(self, param_id: str, value: float) -> None:
        """Send a single parameter update immediately (uses background loop).

        Only works when the orchestrator created the driver stack (`_owns_driver` True).
        """
        raise RuntimeError("send_test_param removed in simplified orchestrator; use create_with_event_loop and call VTSRequest directly")

    # Shutdown: stop all controllers (does not stop the underlying driver)
    def shutdown(self) -> None:
        """Stop all running controllers. Do not manage external driver lifecycle."""
        try:
            self.expression.stop()
        finally:
            try:
                self.body.stop()
            finally:
                try:
                    self.viseme.stop()
                finally:
                    self.presets.stop()


if __name__ == "__main__":
    # Demo that mirrors `test_client` behaviour: run everything on the current asyncio loop
    import asyncio

    async def _demo():
        orch = await VTubeOrchestrator.create_with_event_loop(auto_connect=True)
        # start body loop using an in-memory sample payload (avoids file path issues in demo)
        sample_payload = {'body': {'action': [{'part': 'eyes', 'intent': 'blink', 'side': 'left', 'intensity': 0.6}, {'part': 'mouth', 'intent': 'smile', 'side': 'none', 'intensity': 0.5}, {'part': 'face', 'intent': 'tilt_left', 'side': 'left', 'intensity': 0.4}]},
                        'expression': {'emotion': [{'name': 'serene', 'weight': 1.0}, {'name': 'curious', 'weight': 0.3}], 'duration_scale': 1.2},
                        'viseme': [{'phoneme': 'i', 'start': 0.0, 'end': 0.192, 'strength': 1.0}, {'phoneme': 'ai', 'start': 0.192, 'end': 0.384, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 0.384, 'end': 0.504, 'strength': 1.0}, {'phoneme': 'ai', 'start': 0.504, 'end': 0.888, 'strength': 1.0}, {'phoneme': 'wq', 'start': 0.888, 'end': 1.008, 'strength': 1.0}, {'phoneme': 'ai', 'start': 1.008, 'end': 1.392, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 1.392, 'end': 1.512, 'strength': 1.0}, {'phoneme': 'ai', 'start': 1.512, 'end': 1.704, 'strength': 1.0}, {'phoneme': 'mbp', 'start': 1.704, 'end': 1.944, 'strength': 1.0}, {'phoneme': 'r', 'start': 1.944, 'end': 2.064, 'strength': 1.0}, {'phoneme': 'ai', 'start': 2.064, 'end': 2.256, 'strength': 1.0}, {'phoneme': 'sz', 'start': 2.256, 'end': 2.376, 'strength': 1.0}, {'phoneme': 'ai', 'start': 2.376, 'end': 2.568, 'strength': 1.0}, {'phoneme': 'fv', 'start': 2.568, 'end': 2.688, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 2.688, 'end': 2.808, 'strength': 1.0}, {'phoneme': 'ai', 'start': 2.808, 'end': 3.0, 'strength': 1.0}, {'phoneme': 'fv', 'start': 3.0, 'end': 3.12, 'strength': 1.0}, {'phoneme': 'o', 'start': 3.12, 'end': 3.312, 'strength': 1.0}, {'phoneme': 'r', 'start': 3.312, 'end': 3.432, 'strength': 1.0}, {'phoneme': 'ai', 'start': 3.432, 'end': 3.624, 'strength': 1.0}, {'phoneme': 'sz', 'start': 3.624, 'end': 3.744, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 3.744, 'end': 3.864, 'strength': 1.0}, {'phoneme': 'ai', 'start': 3.864, 'end': 4.248, 'strength': 1.0}, {'phoneme': 'fv', 'start': 4.248, 'end': 4.368, 'strength': 1.0}, {'phoneme': 'ai', 'start': 4.368, 'end': 4.752, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 4.752, 'end': 4.872, 'strength': 1.0}, {'phoneme': 'mbp', 'start': 4.872, 'end': 4.992, 'strength': 1.0}, {'phoneme': 'ai', 'start': 4.992, 'end': 5.184, 'strength': 1.0}, {'phoneme': 'mbp', 'start': 5.184, 'end': 5.304, 'strength': 1.0}, {'phoneme': 'o', 'start': 5.304, 'end': 5.496, 'strength': 1.0}, {'phoneme': 'sz', 'start': 5.496, 'end': 5.616, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 5.616, 'end': 5.736, 'strength': 1.0}, {'phoneme': 'chjsh', 'start': 5.736, 'end': 5.856, 'strength': 1.0}, {'phoneme': 'ai', 'start': 5.856, 'end': 6.048, 'strength': 1.0}, {'phoneme': 'r', 'start': 6.048, 'end': 6.168, 'strength': 1.0}, {'phoneme': 'i', 'start': 6.168, 'end': 6.36, 'strength': 1.0}, {'phoneme': 'chjsh', 'start': 6.36, 'end': 6.48, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 6.48, 'end': 6.6, 'strength': 1.0}, {'phoneme': 'mbp', 'start': 6.6, 'end': 6.72, 'strength': 1.0}, {'phoneme': 'ai', 'start': 6.72, 'end': 6.912, 'strength': 1.0}, {'phoneme': 'sz', 'start': 6.912, 'end': 7.032, 'strength': 1.0}, {'phoneme': 'chjsh', 'start': 7.032, 'end': 7.152, 'strength': 1.0}, {'phoneme': 'ai', 'start': 7.152, 'end': 7.344, 'strength': 1.0}, {'phoneme': 'i', 'start': 7.344, 'end': 7.536, 'strength': 1.0}, {'phoneme': 'sz', 'start': 7.536, 'end': 7.656, 'strength': 1.0}, {'phoneme': 'wq', 'start': 7.656, 'end': 7.776, 'strength': 1.0}, {'phoneme': 'ai', 'start': 7.776, 'end': 8.352, 'strength': 1.0}, {'phoneme': 'fv', 'start': 8.352, 'end': 8.472, 'strength': 1.0}, {'phoneme': 'sz', 'start': 8.472, 'end': 8.592, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 8.592, 'end': 8.712, 'strength': 1.0}, {'phoneme': 'i', 'start': 8.712, 'end': 8.904, 'strength': 1.0}, {'phoneme': 'l', 'start': 8.904, 'end': 9.024, 'strength': 1.0}, {'phoneme': 'ai', 'start': 9.024, 'end': 9.408, 'strength': 1.0}, {'phoneme': 'sz', 'start': 9.408, 'end': 9.528, 'strength': 1.0}, {'phoneme': 'ai', 'start': 9.528, 'end': 10.104, 'strength': 1.0}, {'phoneme': 'i', 'start': 10.104, 'end': 10.296, 'strength': 1.0}, {'phoneme': 'ai', 'start': 10.296, 'end': 10.488, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 10.488, 'end': 10.608, 'strength': 1.0}, {'phoneme': 'u', 'start': 10.608, 'end': 10.8, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 10.8, 'end': 10.92, 'strength': 1.0}, {'phoneme': 'ai', 'start': 10.92, 'end': 11.112, 'strength': 1.0}, {'phoneme': 'chjsh', 'start': 11.112, 'end': 11.232, 'strength': 1.0}, {'phoneme': 'ai', 'start': 11.232, 'end': 11.616, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 11.616, 'end': 11.736, 'strength': 1.0}, {'phoneme': 'ai', 'start': 11.736, 'end': 11.928, 'strength': 1.0}, {'phoneme': 'l', 'start': 11.928, 'end': 12.048, 'strength': 1.0}, {'phoneme': 'wq', 'start': 12.048, 'end': 12.168, 'strength': 1.0}, {'phoneme': 'i', 'start': 12.168, 'end': 12.36, 'strength': 1.0}, {'phoneme': 'sz', 'start': 12.36, 'end': 12.48, 'strength': 1.0}, {'phoneme': 'mbp', 'start': 12.48, 'end': 12.6, 'strength': 1.0}, {'phoneme': 'ai', 'start': 12.6, 'end': 12.792, 'strength': 1.0}, {'phoneme': 'sz', 'start': 12.792, 'end': 12.912, 'strength': 1.0}, {'phoneme': 'ai', 'start': 12.912, 'end': 13.104, 'strength': 1.0}, {'phoneme': 'fv', 'start': 13.104, 'end': 13.224, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 13.224, 'end': 13.344, 'strength': 1.0}, {'phoneme': 'ai', 'start': 13.344, 'end': 13.536, 'strength': 1.0}, {'phoneme': 'wq', 'start': 13.536, 'end': 13.656, 'strength': 1.0}, {'phoneme': 'ai', 'start': 13.656, 'end': 14.04, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 14.04, 'end': 14.16, 'strength': 1.0}, {'phoneme': 'ai', 'start': 14.16, 'end': 14.352, 'strength': 1.0}, {'phoneme': 'mbp', 'start': 14.352, 'end': 14.472, 'strength': 1.0}, {'phoneme': 'ai', 'start': 14.472, 'end': 14.856, 'strength': 1.0}, {'phoneme': 'tdth', 'start': 14.856, 'end': 14.976, 'strength': 1.0}, {'phoneme': 'ai', 'start': 14.976, 'end': 15.168, 'strength': 1.0}, {'phoneme': 'l', 'start': 15.168, 'end': 15.288, 'strength': 1.0}, {'phoneme': 'i', 'start': 15.288, 'end': 15.48, 'strength': 1.0}, {'phoneme': 'fv', 'start': 15.48, 'end': 15.6, 'strength': 1.0}, {'phoneme': 'sz', 'start': 15.6, 'end': 15.72, 'strength': 1.0}, {'phoneme': 'ai', 'start': 15.72, 'end': 15.912, 'strength': 1.0}]}
        orch.process_payload(sample_payload)
        try:
            await asyncio.Event().wait()
        finally:
            orch.shutdown()

    try:
        asyncio.run(_demo())
    except KeyboardInterrupt:
        pass