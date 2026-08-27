import asyncio
import random
from pathlib import Path
from typing import Optional

from presets.preset_loader import PresetLoader


class PresetController:
    def __init__(self, motion_driver, presets_dir: Optional[Path] = None):
        self.motion = motion_driver
        self.presets = PresetLoader(base_dir=presets_dir)
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._name: str = "sleepy"

    def start(self, name: str = "sleepy"):
        if self._running:
            return
        self._name = name
        self._running = True
        self._task = asyncio.create_task(self._loop())

    def change(self, name: str):
        # Cancel current loop and restart with a new preset name.
        self.stop()
        self.start(name)

    def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            self._task = None
        
    async def _loop(self):
        try:
            while self._running:
                motions = self.presets.load_motion(self._name)
                self.motion.trigger_motion(
                    motions,
                    source="preset",
                    priority=0
                )

                # chờ random cho tự nhiên
                await asyncio.sleep(random.uniform(2.5, 4.0))
        except asyncio.CancelledError:
            pass
