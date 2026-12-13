"""Global hotkeys via RegisterHotKey on a dedicated message-pump thread.

Default map (customizable in config.json):
  Ctrl+Alt+S   toggle scaling passthrough
  Ctrl+Alt+F   cycle frame generation mode
  Ctrl+Alt+L   cycle scale filter
  Ctrl+Alt+M   cycle scale mode
  Ctrl+Alt+P   toggle stats overlay
"""

from __future__ import annotations

import threading

from . import win32

VK = {c: ord(c.upper()) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}
VK.update({"F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74,
           "F6": 0x75, "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79,
           "F11": 0x7A, "F12": 0x7B, "ESC": 0x1B})

DEFAULT_MAP = {
    "toggle_passthrough": ("CONTROL|ALT", "S"),
    "cycle_framegen": ("CONTROL|ALT", "F"),
    "cycle_filter": ("CONTROL|ALT", "L"),
    "cycle_mode": ("CONTROL|ALT", "M"),
    "toggle_stats": ("CONTROL|ALT", "P"),
}


def _parse_mods(spec: str) -> int:
    mods = 0
    for part in spec.upper().split("|"):
        part = part.strip()
        if part in ("CTRL", "CONTROL"):
            mods |= win32.MOD_CONTROL
        elif part == "ALT":
            mods |= win32.MOD_ALT
        elif part == "SHIFT":
            mods |= win32.MOD_SHIFT
        elif part == "WIN":
            mods |= win32.MOD_WIN
    return mods


class HotkeyManager:
    def __init__(self, mapping: dict[str, tuple[str, str]] | None = None):
        """mapping: action_name -> (modifiers 'CTRL|ALT', key 'S')"""
        self.mapping = mapping or DEFAULT_MAP
        self.callbacks: dict[str, callable] = {}
        self._thread: threading.Thread | None = None
        self._running = False

    def bind(self, action: str, fn) -> None:
        self.callbacks[action] = fn

    def start(self) -> None:
        win32._win_only()
        self._running = True
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            # the thread blocks in GetMessageW; wake it with a dummy message
            win32.user32.PostThreadMessageW(self._thread.ident, win32.WM_QUIT, 0, 0)
            self._thread.join(timeout=2)

    def _run(self) -> None:
        user32 = win32.user32
        id_to_action = {}
        for i, (action, (mods, key)) in enumerate(self.mapping.items(), start=1):
            vk = VK.get(key.upper())
            if vk is None:
                continue
            try:
                win32.register_hotkey_threadsafe(i, _parse_mods(mods), vk)
                id_to_action[i] = action
            except OSError:
                pass  # combo already taken by another app
        try:
            msg = win32.MSG()
            while self._running:
                ret = user32.GetMessageW(ctypes_ptr(msg), None, 0, 0)
                if ret == 0 or ret == -1:
                    break
                if msg.message == win32.WM_HOTKEY:
                    action = id_to_action.get(int(msg.wParam))
                    fn = self.callbacks.get(action)
                    if fn:
                        try:
                            fn()
                        except Exception:
                            pass
        finally:
            for i in id_to_action:
                win32.unregister_hotkey(i)


def ctypes_ptr(msg):
    import ctypes
    return ctypes.byref(msg)
