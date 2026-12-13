"""Frame-generation engines (cross-platform).

This is NOT LSFG: there is no AI model here.  These are lightweight
interpolators that raise the *perceived* smoothness of a capture stream.

Engines
-------
off       passthrough
dup2x     frame duplication (display each frame twice) — zero cost
blend2x   crossfade midpoint frame — very cheap
interp2x  optical-flow midpoint frame (needs OpenCV) — real interpolation

Usage:
    eng = make_engine("interp2x")
    for out in eng.push(frame_bgr):   # 0..2 frames per pushed frame
        display(out)
    eng.reset()
"""

from __future__ import annotations

import numpy as np

FRAMEGEN_MODES = ("off", "dup2x", "blend2x", "interp2x")

try:
    import cv2
    _HAS_CV2 = True
except ImportError:  # pragma: no cover
    cv2 = None
    _HAS_CV2 = False


class FrameGenEngine:
    mode = "off"

    def push(self, frame_bgr: np.ndarray) -> list[np.ndarray]:
        raise NotImplementedError

    def reset(self) -> None:
        pass


class OffEngine(FrameGenEngine):
    mode = "off"

    def push(self, frame_bgr):
        return [frame_bgr]


class Dup2xEngine(FrameGenEngine):
    mode = "dup2x"

    def push(self, frame_bgr):
        return [frame_bgr, frame_bgr]


class Blend2xEngine(FrameGenEngine):
    """Cheap fake-smooth: emit a crossfaded midpoint + the real frame."""

    mode = "blend2x"

    def __init__(self):
        self.prev = None

    def push(self, frame_bgr):
        if self.prev is None or self.prev.shape != frame_bgr.shape:
            self.prev = frame_bgr
            return [frame_bgr]
        mid = (self.prev.astype(np.uint16) + frame_bgr.astype(np.uint16)) // 2
        self.prev = frame_bgr
        return [mid.astype(np.uint8), frame_bgr]

    def reset(self):
        self.prev = None


class Interp2xEngine(FrameGenEngine):
    """Optical-flow midpoint interpolation (DIS optical flow, Farneback fallback).

    Output order per push: [mid(prev->cur), cur] so the timeline reads
    ... prev, mid, cur, mid, cur ...
    """

    mode = "interp2x"

    def __init__(self):
        if not _HAS_CV2:
            raise RuntimeError("interp2x needs OpenCV:  pip install opencv-python")
        self.prev_gray = None
        self.prev = None
        self.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST)

    def push(self, frame_bgr):
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        if self.prev_gray is None or gray.shape != self.prev_gray.shape:
            self.prev, self.prev_gray = frame_bgr, gray
            return [frame_bgr]
        try:
            flow = self.dis.calc(gray, self.prev_gray, None)  # cur <- prev motion
        except cv2.error:
            flow = cv2.calcOpticalFlowFarneback(
                self.prev_gray, gray, None, 0.5, 3, 15, 3, 5, 1.2, 0)
        mid = self._warp_mid(flow, self.prev, frame_bgr)
        self.prev, self.prev_gray = frame_bgr, gray
        return [mid, frame_bgr]

    @staticmethod
    def _warp_mid(flow: np.ndarray, prev: np.ndarray, cur: np.ndarray) -> np.ndarray:
        """Warp both frames to the midpoint time using half the flow field."""
        h, w = flow.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        fx, fy = flow[:, :, 0] * 0.5, flow[:, :, 1] * 0.5
        # prev warped forward to midpoint
        map_prev = (xx + fx, yy + fy)
        # cur warped backward to midpoint (flow is cur<-prev, so backward is -)
        map_cur = (xx - fx, yy - fy)
        warped_prev = cv2.remap(prev, map_prev[0], map_prev[1], cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_REPLICATE)
        warped_cur = cv2.remap(cur, map_cur[0], map_cur[1], cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_REPLICATE)
        return ((warped_prev.astype(np.uint16) + warped_cur.astype(np.uint16)) // 2).astype(np.uint8)

    def reset(self):
        self.prev = self.prev_gray = None


_ENGINES = {
    "off": OffEngine,
    "dup2x": Dup2xEngine,
    "blend2x": Blend2xEngine,
    "interp2x": Interp2xEngine,
}


def make_engine(mode: str) -> FrameGenEngine:
    if mode not in _ENGINES:
        raise ValueError(f"unknown framegen mode {mode!r}; pick from {FRAMEGEN_MODES}")
    if mode == "interp2x" and not _HAS_CV2:
        raise RuntimeError("interp2x needs OpenCV:  pip install opencv-python")
    return _ENGINES[mode]()


def available_modes() -> tuple[str, ...]:
    return FRAMEGEN_MODES if _HAS_CV2 else tuple(m for m in FRAMEGEN_MODES if m != "interp2x")
