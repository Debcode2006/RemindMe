"""Routes raw Windows messages to handlers by message id, deduplicated.

Qt hands the same native message to the filter more than once (spike finding); a single
"last message" slot is not enough once more than one message id is in play, so duplicates are
tracked per message id. See docs/ARCHITECTURE.md section 8.
"""

from collections.abc import Callable
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter


class NativeEventRouter(QAbstractNativeEventFilter):
    def __init__(self):
        super().__init__()
        self._handlers: dict[int, list[Callable[[wintypes.MSG], None]]] = {}
        self._last_by_message: dict[int, tuple[int, int, int, int]] = {}

    def on(self, message_id: int, handler: Callable[[wintypes.MSG], None]) -> None:
        self._handlers.setdefault(message_id, []).append(handler)

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            key = (msg.message, msg.wParam, msg.lParam, msg.time)
            if self._last_by_message.get(msg.message) == key:
                return False, 0
            self._last_by_message[msg.message] = key
            for handler in self._handlers.get(msg.message, ()):
                handler(msg)
        return False, 0
