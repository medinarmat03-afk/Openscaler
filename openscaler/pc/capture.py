"""Capture thread: keeps the latest raw BGR frame of the target window.

Uses a reusable DIB surface (win32.DibSurface). Designed so the pipeline can
consume `latest()` at whatever rate it likes; capture keeps overwriting.

On non-Windows this module still imports (for tests) but Capture.start()
raises — capture is inherently a Track 1 (Windows) feature.
"""

from __future__ import annotations

import threading
import time

from . import win32


class CaptureSource:
    """Captures either a window (by hwnd) or a fixed screen region."""

    def __init__(self, hwnd: int | None = None, region: tuple[int, int, int, int] | None = None,
                 max_size: tuple[int, int] = (1920, 1080)):
        if hwnd is None and region is None:
            raise ValueError("need hwnd or region")
        self.hwnd = hwnd
        self.region = region
        self.max_size = max_size
        self._surface: win32.DibSurface | None = None
        self._lock = threading.Lock()
        self._latest = None
        self._latest_ts = 0.0
        self._thread: threading.Thread | None = None
        self._running = False
        self.fps_actual = 0.0

    # -- lifecycle ----------------------------------------------------------
    def start(self, capture_fps: int = 60) -> None:
        win32._win_only()
        if self.hwnd:
            _, _, w, h = win32.window_rect(self.hwnd)
        else:
            x, y, w, h = self.region
        w = min(max(2, w), self.max_size[0])
        h = min(max(2, h), self.max_size[1])
        self._surface = win32.DibSurface(w, h)
        self._running = True
        self._thread = threading.Thread(target=self._loop, args=(capture_fps,),
                                        name="capture", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
        if self._surface:
            self._surface.close()
            self._surface = None

    def set_capture_fps(self, fps: int) -> None:
        self._capture_fps = max(1, int(fps))

    # -- data ---------------------------------------------------------------
    def latest(self):
        """(bgr_frame, ts) or (None, 0)."""
        with self._lock:
            return self._latest, self._latest_ts

    # -- internals ----------------------------------------------------------
    def _loop(self, capture_fps: int) -> None:
        self._capture_fps = max(1, int(capture_fps))
        interval = 1.0 / self._capture_fps
        frames = 0
        t_fps = time.perf_counter()
        while self._running:
            t0 = time.perf_counter()
            try:
                if self.hwnd:
                    frame = self._surface.grab_window(self.hwnd)
                else:
                    x, y, w, h = self.region
                    frame = self._surface.grab_screen_region(x, y, w, h)
                with self._lock:
                    self._latest = frame
                    self._latest_ts = time.time()
            except Exception:
                # target window probably closed; keep trying slowly
                time.sleep(0.5)
            frames += 1
            now = time.perf_counter()
            if now - t_fps >= 1.0:
                self.fps_actual = frames / (now - t_fps)
                frames, t_fps = 0, now
            # pace to capture_fps
            elapsed = time.perf_counter() - t0
            time.sleep(max(0.0, interval - elapsed))
