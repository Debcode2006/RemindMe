import ctypes
from ctypes import wintypes

from remindme.platform_win.native_event_router import NativeEventRouter

EVENT_TYPE = b"windows_generic_MSG"


def _msg(message, w_param=0, l_param=0, time=0):
    msg = wintypes.MSG(0, message, w_param, l_param, time, wintypes.POINT(0, 0))
    return msg, ctypes.addressof(msg)


def test_routes_by_message_id():
    router = NativeEventRouter()
    seen = []
    router.on(1, seen.append)
    router.on(2, seen.append)
    _, addr = _msg(1, w_param=42)
    router.nativeEventFilter(EVENT_TYPE, addr)
    assert len(seen) == 1
    assert seen[0].wParam == 42


def test_ignores_other_event_types():
    router = NativeEventRouter()
    seen = []
    router.on(1, seen.append)
    _, addr = _msg(1)
    router.nativeEventFilter(b"some_other_type", addr)
    assert seen == []


def test_deduplicates_the_same_message_delivered_twice():
    router = NativeEventRouter()
    seen = []
    router.on(5, seen.append)
    _, addr = _msg(5, w_param=1, l_param=2, time=100)
    router.nativeEventFilter(EVENT_TYPE, addr)
    router.nativeEventFilter(EVENT_TYPE, addr)  # Qt hands it to the filter twice
    assert len(seen) == 1


def test_does_not_drop_a_genuinely_new_message_with_the_same_id():
    router = NativeEventRouter()
    seen = []
    router.on(5, seen.append)
    _, addr1 = _msg(5, w_param=1, time=100)
    _, addr2 = _msg(5, w_param=2, time=101)
    router.nativeEventFilter(EVENT_TYPE, addr1)
    router.nativeEventFilter(EVENT_TYPE, addr2)
    assert len(seen) == 2


def test_tracks_duplicates_independently_per_message_id():
    """A single 'last message' slot is not enough once more than one id is in play."""
    router = NativeEventRouter()
    seen = []
    router.on(1, seen.append)
    router.on(2, seen.append)
    _, addr1 = _msg(1, time=10)
    _, addr2 = _msg(2, time=10)
    router.nativeEventFilter(EVENT_TYPE, addr1)
    router.nativeEventFilter(EVENT_TYPE, addr2)
    router.nativeEventFilter(EVENT_TYPE, addr1)  # still a duplicate of the first, for id 1
    assert len(seen) == 2
