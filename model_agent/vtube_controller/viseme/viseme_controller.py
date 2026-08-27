import asyncio
from pathlib import Path
from typing import Optional

from .phoneme_mapper import PhonemeMapper


class VisemeController:
    def __init__(self, motion_driver, viseme_loader=None):
        self.motion = motion_driver
        self.mapper = PhonemeMapper(viseme_loader=viseme_loader)
        self._task: Optional[asyncio.Task] = None

    def start(self, input_json: Path | str):
        # Fire-and-forget task to process a viseme json file and trigger motions.
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._run_once(Path(input_json)))


    def start_payload(self, payload: list | dict):
        """Run once from an in-memory payload (list of phoneme events)."""
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._run_once_payload(payload))

    async def _run_once(self, input_path: Path):
        motions = self.mapper.compile_file(input_path)
        self.motion.trigger_motion(motions, source="viseme", priority=0)


    async def _run_once_payload(self, payload: list | dict):
        # PhonemeMapper.compile accepts a list of events
        events = payload if isinstance(payload, list) else list(payload or [])
        motions = self.mapper.compile(events)
        self.motion.trigger_motion(motions, source="viseme", priority=0)

    def stop(self):
        if self._task:
            self._task.cancel()
            self._task = None
    