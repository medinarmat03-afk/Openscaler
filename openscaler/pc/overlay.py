"""Borderless-topmost overlay window: renders scaled frames and (optionally)
forwards input to the target game window.

Design
------
One thread owns the Win32 window and its message loop.  A WM_TIMER drives
rendering (GDI StretchDIBits); input messages are mapped through the scale
transform and PostMessage'd to the game window.

Two click modes:
  pass-through  (WS_EX_TRANSPARENT) — overlay ignores input; good for stats.
  forward       — overlay captures input and forwards it to the game window,
                  with coordinates mapped from scaled space back to game space.

Input forwarding via PostMessage works for most windowed apps/games that read
standard messages; games using Raw Input may not see mouse motion (documented
limitation — LS hooks much deeper than a $0 Python app can).

Threading contract: Overlay runs its own thread; `submit(frame_bgr)` is safe
from any thread; callbacks run on the overlay thread.
"""

from __future__ import annotations

import ctypes
import threading
import time

import numpy as np

from . import win32

if win32.IS_WINDOWS:
    from ctypes import wintypes


class OverlayConfig:
    def __init__(self, out_w: int, out_h: int, click_through: bool = False,
                 show_stats: bool = True, out_fps: int = 60, title: str = "OpenScaler"):
        self.out_w, self.out_h = out_w, out_h
        self.click_through = click_through
        self.show_stats = show_stats
        self.out_fps = max(1, min(240, out_fps))
        self.title = title


class Overlay:
    def __init__(self, cfg: OverlayConfig, target_hwnd: int | None = None,
                 on_input=None):
        win32._win_only()
        self.cfg = cfg
        self.target_hwnd = target_hwnd
        self.on_input = on_input  # optional hook(msg_type, wparam, lparam)
        self._frame: np.ndarray | None = None
        self._frame_lock = threading.Lock()
        self._stats = ""
        self._stats_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._hwnd = None
        self._running = False
        self.frames_presented = 0

        # coordinate mapping state (set by set_mapping from the app)
        self.map_scale = 1.0
        self.map_off = (0, 0)

    # ------------------------------------------------------------------ API
    def submit(self, frame_bgr: np.ndarray) -> None:
        with self._frame_lock:
            self._frame = frame_bgr

    def set_stats(self, text: str) -> None:
        with self._stats_lock:
            self._stats = text

    def set_mapping(self, scale: float, offset: tuple[int, int]) -> None:
        self.map_scale, self.map_off = scale, offset

    def set_out_fps(self, fps: int) -> None:
        self.cfg.out_fps = max(1, min(240, int(fps)))
        if self._hwnd:
            win32.user32.KillTimer(self._hwnd, 1)
            win32.user32.SetTimer(self._hwnd, 1, max(1, 1000 // self.cfg.out_fps), None)

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run, name="overlay", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=5):
            raise RuntimeError("overlay window failed to start")

    def stop(self) -> None:
        self._running = False
        if self._hwnd:
            win32.user32.PostMessageW(self._hwnd, win32.WM_CLOSE, 0, 0)
        if self._thread:
            self._thread.join(timeout=3)

    # ------------------------------------------------------------ internals
    def _run(self) -> None:
        user32, gdi32 = win32.user32, win32.gdi32
        hinst = win32.kernel32.GetModuleHandleW(None)

        self._wndproc = win32.WNDPROC(self._proc)
        wc = win32.WNDCLASSW()
        wc.style = 0
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.hbrBackground = gdi32.GetStockObject(0)  # BLACK_BRUSH = 0? use NULL_BRUSH
        wc.hbrBackground = 0
        wc.hCursor = user32.LoadCursorW(None, 32512)  # IDC_ARROW
        wc.lpszClassName = "OpenScalerOverlay"
        if not user32.RegisterClassW(ctypes.byref(wc)):
            # already registered in this process — fine
            pass

        exstyle = win32.WS_EX_TOPMOST | win32.WS_EX_TOOLWINDOW
        if self.cfg.click_through:
            exstyle |= win32.WS_EX_LAYERED | win32.WS_EX_TRANSPARENT

        hwnd = user32.CreateWindowExW(
            exstyle, "OpenScalerOverlay", self.cfg.title,
            win32.WS_POPUP | win32.WS_VISIBLE,
            0, 0, self.cfg.out_w, self.cfg.out_h,
            None, None, hinst, None)
        if not hwnd:
            self._ready.set()
            raise OSError("CreateWindowExW failed")
        self._hwnd = hwnd
        user32.SetWindowPos(hwnd, win32.HWND_TOPMOST, 0, 0,
                            self.cfg.out_w, self.cfg.out_h, win32.SWP_SHOWWINDOW)
        user32.SetTimer(hwnd, 1, max(1, 1000 // self.cfg.out_fps), None)
        self._ready.set()

        msg = win32.MSG()
        while self._running:
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret == 0 or ret == -1:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _proc(self, hwnd, uMsg, wParam, lParam):
        user32, gdi32 = win32.user32, win32.gdi32
        if uMsg == win32.WM_TIMER:
            self._render(hwnd)
            return 0
        if uMsg == win32.WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        if uMsg == win32.WM_DESTROY:
            user32.KillTimer(hwnd, 1)
            user32.PostQuitMessage(0)
            return 0
        if self.target_hwnd and (uMsg in win32.MOUSE_MESSAGES or uMsg in win32.KEY_MESSAGES):
            self._forward_input(uMsg, wParam, lParam)
            return 0
        return user32.DefWindowProcW(hwnd, uMsg, wParam, lParam)

    def _forward_input(self, uMsg, wParam, lParam) -> None:
        """Map overlay coords -> game coords and PostMessage to the game."""
        if self.on_input:
            self.on_input(uMsg, wParam, lParam)
        if uMsg in win32.MOUSE_MESSAGES:
            if uMsg == win32.WM_MOUSEWHEEL:
                # wheel lparam holds *screen* coords; nothing to map, pass along
                win32.post_input(self.target_hwnd, uMsg, wParam, lParam)
                return
            x = ctypes.c_short(lParam & 0xFFFF).value
            y = ctypes.c_short((lParam >> 16) & 0xFFFF).value
            gx = int((x - self.map_off[0]) / self.map_scale)
            gy = int((y - self.map_off[1]) / self.map_scale)
            gx = max(0, gx)
            gy = max(0, gy)
            mapped = (gy << 16) | (gx & 0xFFFF)
            win32.post_input(self.target_hwnd, uMsg, wParam, mapped)
        else:
            win32.post_input(self.target_hwnd, uMsg, wParam, lParam)

    def _render(self, hwnd) -> None:
        user32, gdi32 = win32.user32, win32.gdi32
        hdc = user32.GetDC(hwnd)
        if not hdc:
            return
        try:
            with self._frame_lock:
                frame = self._frame
            if frame is not None:
                win32.blit_bgr(hdc, frame, 0, 0, self.cfg.out_w, self.cfg.out_h)
            else:
                win32.fill_black(hdc, 0, 0, self.cfg.out_w, self.cfg.out_h)
            self.frames_presented += 1
            if self.cfg.show_stats:
                with self._stats_lock:
                    text = self._stats
                if text:
                    self._draw_text(hdc, text, 12, 12)
        finally:
            user32.ReleaseDC(hwnd, hdc)

    @staticmethod
    def _draw_text(hdc, text: str, x: int, y: int) -> None:
        user32, gdi32 = win32.user32, win32.gdi32
        # transparent background
        gdi32.SetBkMode(hdc, 1)  # TRANSPARENT
        for i, line in enumerate(text.splitlines()):
            # shadow
            gdi32.SetTextColor(hdc, 0x000000)
            user32.TextOutW(hdc, x + 1, y + 1 + i * 18, line, len(line))
            gdi32.SetTextColor(hdc, 0x00FF00)
            user32.TextOutW(hdc, x, y + i * 18, line, len(line))
