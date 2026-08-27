from __future__ import annotations

import asyncio
import json
import threading
import tkinter as tk
from pathlib import Path
from typing import List, Dict, Any

from vts.vts import vts
from vts import VTSRequest
from ui.slider import Slider


PARAMS_PATH = Path(__file__).resolve().parents[1] / "params" / "param_list.json"


class VTSAsyncBridge:
    def __init__(self, client: vts) -> None:
        self.client = client
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._connected = False

    def start(self) -> None:
        self._thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def connect_and_auth(self, *, timeout: float = 5.0, token_timeout: float = 60.0):
        fut = asyncio.run_coroutine_threadsafe(
            self.client.connect_and_auth(timeout=timeout, token_timeout=token_timeout),
            self.loop,
        )
        return fut

    def submit(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def close(self):
        try:
            asyncio.run_coroutine_threadsafe(self.client.close(), self.loop).result(timeout=3)
        except Exception:
            pass
        try:
            self.loop.call_soon_threadsafe(self.loop.stop)
        except Exception:
            pass


def load_params() -> List[Dict[str, Any]]:
    try:
        if PARAMS_PATH.exists():
            data = json.loads(PARAMS_PATH.read_text(encoding="utf-8"))
            # Format 1: simple list of names
            if isinstance(data, list):
                return [{"name": str(x), "min": -1.0, "max": 1.0, "defaultValue": 0.0} for x in data]
            # Format 2: VTS-style parameter list object
            if isinstance(data, dict) and isinstance(data.get("defaultParameters"), list):
                params = []
                for p in data["defaultParameters"]:
                    try:
                        params.append({
                            "name": str(p.get("name")),
                            "min": float(p.get("min", -1.0)),
                            "max": float(p.get("max", 1.0)),
                            "defaultValue": float(p.get("defaultValue", 0.0)),
                        })
                    except Exception:
                        continue
                if params:
                    return params
    except Exception:
        pass
    # Fallback sample params
    return [
        {"name": "EyeLeftX", "min": -1.0, "max": 1.0, "defaultValue": 0.0},
        {"name": "EyeRightX", "min": -1.0, "max": 1.0, "defaultValue": 0.0},
        {"name": "MouthSmile", "min": 0.0, "max": 1.0, "defaultValue": 0.0},
        {"name": "MouthOpen", "min": 0.0, "max": 1.0, "defaultValue": 0.0},
    ]


def main() -> int:
    root = tk.Tk()
    root.title("VTS Debug Sliders")

    status_var = tk.StringVar(value="Connecting…")
    status_label = tk.Label(root, textvariable=status_var)
    status_label.pack(side=tk.TOP, anchor=tk.W, padx=8, pady=8)

    sliders_frame = tk.Frame(root)
    sliders_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

    client = vts()
    bridge = VTSAsyncBridge(client)
    bridge.start()

    req = VTSRequest(client)

    def on_slider_change(param_name: str, value: float):
        # Schedule async set_param without blocking UI
        bridge.submit(
            req.set_param(param_id=param_name, value=float(value))
        )

    # Build sliders from params file
    for spec in load_params():
        s = Slider(
            sliders_frame,
            name=spec.get("name", "Param"),
            initial=spec.get("defaultValue", 0.0),
            min_val=spec.get("min", -1.0),
            max_val=spec.get("max", 1.0),
            on_change=on_slider_change,
        )
        s.pack(fill=tk.X, padx=8, pady=4)

    # Connect and auth asynchronously; update status when done
    def _on_connected(_):
        # Called on worker thread – schedule UI update on main thread
        root.after(0, lambda: status_var.set("Connected"))

    fut = bridge.connect_and_auth()
    fut.add_done_callback(_on_connected)

    def on_close():
        try:
            bridge.close()
        finally:
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
