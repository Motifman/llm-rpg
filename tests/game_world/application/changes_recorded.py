from __future__ import annotations

from collections.abc import Callable


class ChangesRecorded:
    """世界と一緒に確定する変更の代わり。書く・配る・捨てるが呼ばれた順と、呼ばれたときの様子を残す。"""

    def __init__(
        self, *, on_write: Callable[[], None] = lambda: None, seen_at_hand_off: Callable[[], object] = lambda: None
    ) -> None:
        self.calls: list[str] = []
        self.seen_at_hand_off: object = None
        self._on_write = on_write
        self._seen_at_hand_off = seen_at_hand_off

    def write(self) -> None:
        self.calls.append("write")
        self._on_write()

    def hand_off(self) -> None:
        self.calls.append("hand_off")
        self.seen_at_hand_off = self._seen_at_hand_off()

    def discard(self) -> None:
        self.calls.append("discard")
