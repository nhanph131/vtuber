from __future__ import annotations

import asyncio
import time
from enum import Enum
from typing import Dict, List, Tuple, Optional

# =========================
# Helper: easing functions
# =========================

def ease_linear(t: float) -> float:
    return t


def ease_in_out(t: float) -> float:
    # smoothstep
    return t * t * (3 - 2 * t)


EASING_FUNC = {
    "linear": ease_linear,
    "ease_in_out": ease_in_out,
}


# =========================
# Channel state
# =========================

class ChannelState(Enum):
    IDLE = 0       # không có motion
    RUNNING = 1    # đang chạy segment


# =========================
# ParamChannel
# =========================

class ParamChannel:
    """
    Điều khiển 1 parameter duy nhất.

    - Mỗi channel có queue các segment (value, duration, easing)
    - Khi queue rỗng → IDLE
    - step(dt) trả về (value, changed)
    """

    def __init__(self, param_id: str):
        self.param_id = param_id

        self.state: ChannelState = ChannelState.IDLE

        self.current: float = 0.0
        self.start: float = 0.0
        self.target: float = 0.0

        self.duration: float = 0.0
        self.elapsed: float = 0.0

        self.easing = ease_linear

        self.queue: List[Tuple[float, float, str]] = []

        self._last_sent: Optional[float] = None

    # -------- API cho bên ngoài --------

    def push(self, value: float, duration: float, easing: str = "linear"):
        """
        Đẩy 1 segment vào queue.
        Segment sẽ chạy sau khi segment trước hoàn thành.
        """
        self.queue.append((float(value), float(duration), easing))

        # Nếu đang idle thì bắt đầu luôn
        if self.state == ChannelState.IDLE:
            self._start_next_segment()

    def is_idle(self) -> bool:
        return self.state == ChannelState.IDLE

    # -------- Internal logic --------

    def _start_next_segment(self):
        """
        Lấy segment tiếp theo trong queue và setup trạng thái RUNNING
        """
        if not self.queue:
            self.state = ChannelState.IDLE
            return

        value, duration, easing_name = self.queue.pop(0)

        self.start = self.current
        self.target = value
        self.duration = max(duration, 1e-6)
        self.elapsed = 0.0
        self.easing = EASING_FUNC.get(easing_name, ease_linear)

        self.state = ChannelState.RUNNING

    def step(self, dt: float) -> Tuple[float, bool]:
        """
        Cập nhật channel theo thời gian dt (giây)

        Returns:
            value: giá trị hiện tại
            changed: có thay đổi so với lần gửi trước không
        """
        if self.state == ChannelState.IDLE:
            return self.current, False

        self.elapsed += dt
        t = min(self.elapsed / self.duration, 1.0)
        k = self.easing(t)

        self.current = self.start + (self.target - self.start) * k

        # Kiểm tra thay đổi để tránh spam request
        changed = (
            self._last_sent is None
            or abs(self.current - self._last_sent) > 1e-4
        )

        if t >= 1.0:
            # Segment kết thúc
            self.current = self.target
            self._start_next_segment()

        if changed:
            self._last_sent = self.current

        return self.current, changed


# =========================
# ParamDriver
# =========================

class ParamDriver:
    """
    Driver trung tâm:

    - Quản lý nhiều ParamChannel
    - Tick loop async
    - Gom update và gửi sang VTubeStudio
    """

    def __init__(
        self,
        vts_request,
        *,
        fps: int = 30,
    ):
        self.vts = vts_request

        self.channels: Dict[str, ParamChannel] = {}

        self.fps = fps
        self._dt = 1.0 / fps

        self._task: Optional[asyncio.Task] = None
        self._running = False

    # -------- API public --------

    def start(self):
        """
        Bắt đầu vòng lặp driver (chỉ gọi 1 lần)
        """
        if self._running:
            return

        self._running = True
        self._task = asyncio.create_task(self._run())

    def stop(self):
        """
        Dừng driver (huỷ task)
        """
        self._running = False
        if self._task:
            self._task.cancel()
            self._task = None

    def push(
        self,
        param_id: str,
        value: float,
        duration: float,
        *,
        easing: str = "linear",
    ):
        """
        Đẩy 1 segment cho 1 param
        """
        channel = self.channels.get(param_id)
        if channel is None:
            channel = ParamChannel(param_id)
            self.channels[param_id] = channel

        channel.push(value, duration, easing)

    def push_sequence(
        self,
        param_id: str,
        sequence: List[Tuple[float, float]],
        *,
        easing: str = "linear",
    ):
        """
        Đẩy nhiều segment liên tiếp cho 1 param

        Example:
            push_sequence("EyeOpenLeft", [
                (0.0, 0.1),
                (1.0, 0.15),
                (0.0, 0.1),
            ])
        """
        for value, duration in sequence:
            self.push(param_id, value, duration, easing=easing)

    # -------- Main loop --------

    async def _run(self):
        """
        Tick loop chính.

        - Chỉ gửi request nếu có param ACTIVE
        - Khi toàn bộ channel IDLE → không gửi gì
        """
        last_time = time.perf_counter()

        try:
            while self._running:
                now = time.perf_counter()
                dt = now - last_time
                last_time = now

                updates: Dict[str, float] = {}

                active = False

                for pid, channel in self.channels.items():
                    value, changed = channel.step(dt)
                    if not channel.is_idle():
                        active = True
                    if changed:
                        updates[pid] = value

                # Chỉ gửi khi có update thực sự
                if updates:
                    await self.vts.set_list_params(values=updates)

                # Nếu không có channel active → ngủ lâu hơn
                if not active:
                    await asyncio.sleep(0.05)
                else:
                    await asyncio.sleep(self._dt)

        except asyncio.CancelledError:
            pass
