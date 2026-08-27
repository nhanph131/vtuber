from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from .body_mapper import BodyMapper


class BodyController:
    """Controller to run body intents via BodyMapper and MotionDriver."""

    def __init__(self, motion_driver, *, body_yaml: Path | str | None = None):
        self.motion = motion_driver
        self.mapper = BodyMapper(body_yaml)
        self._task: Optional[asyncio.Task] = None

    def start(self, input_json: Path | str):
        """Run once: read payload from json, build motions, trigger motion driver."""
        self._cancel_running()
        self._task = asyncio.create_task(self._run_once(Path(input_json)))


    def start_payload(self, payload: dict):
        """Run once from an in-memory payload dict."""
        self._cancel_running()
        self._task = asyncio.create_task(self._run_once_payload(payload))

    def start_loop(self, input_json: Path | str, *, interval: float = 2.0):
        """Loop for testing continuity: re-read the json and replay every interval seconds."""
        self._cancel_running()
        self._task = asyncio.create_task(self._run_loop(Path(input_json), interval))


    def start_loop_payload(self, payload: dict, *, interval: float = 2.0):
        """Loop using an in-memory payload replayed every `interval` seconds."""
        self._cancel_running()
        self._task = asyncio.create_task(self._run_loop_payload(payload, interval))

    def stop(self):
        self._cancel_running()

    def _cancel_running(self):
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = None

    async def _run_once(self, input_path: Path):
        motions = self.mapper.compile_file(input_path)
        if motions:
            self.motion.trigger_motion(motions, source="body", priority=0)


    async def _run_once_payload(self, payload: dict):
        motions = self.mapper.compile_payload(payload)
        if motions:
            self.motion.trigger_motion(motions, source="body", priority=0)

    async def _run_loop(self, input_path: Path, interval: float):
        try:
            while True:
                await self._run_once(input_path)
                await asyncio.sleep(max(interval, 0.1))
        except asyncio.CancelledError:
            return


    async def _run_loop_payload(self, payload: dict, interval: float):
        try:
            while True:
                await self._run_once_payload(payload)
                await asyncio.sleep(max(interval, 0.1))
        except asyncio.CancelledError:
            return


if __name__ == "__main__":
    class _PrintMotionDriver:
        def trigger_motion(self, motions, *, priority=0, source=None):
            print("Trigger motion", {"priority": priority, "source": source})
            for m in motions:
                print(m)

    async def _main():
        input_path = Path(__file__).with_name("input.json")
        controller = BodyController(_PrintMotionDriver())
        await controller._run_once(input_path)

    asyncio.run(_main())
