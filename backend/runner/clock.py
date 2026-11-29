from __future__ import annotations


class SimClock:
    tick_s = 0.1

    def __init__(self) -> None:
        self._ticks = 0

    @property
    def seconds(self) -> float:
        return round(self._ticks * self.tick_s, 1)

    def tick(self) -> None:
        self._ticks += 1
