# [LINUX-PORT-CRITICAL] Linux input idle tracker for MainQuestTask handover
import ctypes
import glob
import os
import selectors
import threading
import time

_VIRTUAL_DEVICE_TOKENS = (
    'ok-script',
    'uinput',
    'ydotool',
    'libei',
    'gamescope',
    'virtual',
)

# Linux evdev codes matching Windows VK_LBUTTON..VK_MBUTTON, Enter, Shift, Alt, Esc, Space, W/A/S/D/F.
_WATCHED_KEY_CODES = frozenset({
    1,    # KEY_ESC
    17,   # KEY_W
    28,   # KEY_ENTER
    30,   # KEY_A
    31,   # KEY_S
    32,   # KEY_D
    33,   # KEY_F
    42,   # KEY_LEFTSHIFT
    54,   # KEY_RIGHTSHIFT
    56,   # KEY_LEFTALT
    57,   # KEY_SPACE
    96,   # KEY_KPENTER
    100,  # KEY_RIGHTALT
    272,  # BTN_LEFT
    273,  # BTN_RIGHT
    274,  # BTN_MIDDLE
})

_EV_KEY = 1
_EV_REL = 2
_EV_ABS = 3


def _is_virtual_device_name(name: str) -> bool:
    lowered = (name or '').lower()
    return any(token in lowered for token in _VIRTUAL_DEVICE_TOKENS)


def _query_x11_idle_ms() -> int | None:
    """Query X11 MIT-SCREEN-SAVER idle duration in milliseconds, or None if unavailable."""
    if not os.environ.get('DISPLAY'):
        return None
    try:
        class _XScreenSaverInfo(ctypes.Structure):
            _fields_ = [
                ('window', ctypes.c_ulong),
                ('state', ctypes.c_int),
                ('kind', ctypes.c_int),
                ('til_or_since', ctypes.c_ulong),
                ('idle', ctypes.c_ulong),
                ('event_mask', ctypes.c_ulong),
            ]

        x11 = ctypes.CDLL('libX11.so.6')
        xss = ctypes.CDLL('libXss.so.1')
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(_XScreenSaverInfo)
        xss.XScreenSaverQueryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(_XScreenSaverInfo),
        ]
        x11.XFree.argtypes = [ctypes.c_void_p]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]

        dpy = x11.XOpenDisplay(None)
        if not dpy:
            return None
        try:
            root = x11.XDefaultRootWindow(dpy)
            info = xss.XScreenSaverAllocInfo()
            if not info:
                return None
            try:
                if xss.XScreenSaverQueryInfo(dpy, root, info):
                    return int(info.contents.idle)
                return None
            finally:
                x11.XFree(info)
        finally:
            x11.XCloseDisplay(dpy)
    except Exception:
        return None


class _LinuxIdleTracker:
    """Track physical keyboard and mouse activity via evdev without blocking callers."""

    def __init__(self):
        self._lock = threading.Lock()
        self._last_input = 0.0
        self._pressed: set[int] = set()
        self._started = False
        self._active = False
        self._thread: threading.Thread | None = None

    def ensure_started(self) -> bool:
        with self._lock:
            if self._started:
                return self._active
            self._started = True
        devices = self._open_physical_devices()
        if not devices:
            return False
        with self._lock:
            self._active = True
            self._thread = threading.Thread(
                target=self._run_loop,
                args=(devices,),
                name='linux_idle_tracker',
                daemon=True,
            )
            self._thread.start()
        return True

    def _open_physical_devices(self):
        try:
            import evdev
        except Exception:
            return []
        devices = []
        for path in sorted(glob.glob('/dev/input/event*')):
            if not os.access(path, os.R_OK):
                continue
            try:
                dev = evdev.InputDevice(path)
                if _is_virtual_device_name(dev.name):
                    dev.close()
                    continue
                caps = dev.capabilities()
                key_caps = set(caps.get(_EV_KEY, ()))
                has_pointer = bool(key_caps & {272, 273, 274}) or _EV_REL in caps
                has_keyboard = bool(key_caps & _WATCHED_KEY_CODES)
                if has_pointer or has_keyboard:
                    devices.append(dev)
                else:
                    dev.close()
            except Exception:
                continue
        return devices

    def record_event(self, ev_type: int, code: int, value: int, now: float | None = None) -> None:
        if ev_type not in (_EV_KEY, _EV_REL, _EV_ABS):
            return
        ts = time.monotonic() if now is None else now
        with self._lock:
            self._last_input = ts
            if ev_type == _EV_KEY:
                if value == 1:
                    self._pressed.add(code)
                elif value == 0:
                    self._pressed.discard(code)

    def is_idle(self, idle_seconds: float = 2.0, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        with self._lock:
            if self._pressed & _WATCHED_KEY_CODES:
                return False
            if self._last_input <= 0.0:
                return True
            return (ts - self._last_input) >= idle_seconds

    def _run_loop(self, devices) -> None:
        selector = selectors.DefaultSelector()
        for dev in devices:
            try:
                selector.register(dev, selectors.EVENT_READ)
            except Exception:
                try:
                    dev.close()
                except Exception:
                    pass
        try:
            while selector.get_map():
                for key, _ in selector.select(timeout=1.0):
                    dev = key.fileobj
                    try:
                        for event in dev.read():
                            self.record_event(event.type, event.code, event.value)
                    except OSError:
                        try:
                            selector.unregister(dev)
                        except Exception:
                            pass
                        try:
                            dev.close()
                        except Exception:
                            pass
        finally:
            for key in list(selector.get_map().values()):
                try:
                    key.fileobj.close()
                except Exception:
                    pass
            selector.close()
            with self._lock:
                self._active = False


_tracker = _LinuxIdleTracker()


def linux_player_idle(executor, idle_seconds: float = 2.0) -> bool:
    """Return True when the tracked game window is unfocused or the player has been idle."""
    device_manager = getattr(executor, 'device_manager', None)
    window = getattr(device_manager, 'hwnd_window', None) if device_manager is not None else None
    if window is None or not window.is_foreground():
        return True
    if _tracker.ensure_started():
        return _tracker.is_idle(idle_seconds)
    idle_ms = _query_x11_idle_ms()
    if idle_ms is not None:
        return idle_ms >= int(idle_seconds * 1000)
    return True
