"""Scaling / upscaling filters (cross-platform, numpy + optional OpenCV).

Frames are BGR uint8 (H, W, 3) — the native OpenCV channel order, so the fast
path needs no conversion.  Falls back to Pillow when OpenCV is absent.

Modes
-----
stretch   fill the whole output, ignore aspect ratio
aspect    letterbox/pillarbox, preserve aspect ratio (default)
integer   only whole-number scale factors (crisp pixels, black bars)
center    1:1 (or integer if it fits), centered

Filters
-------
nearest   blocky, zero interpolation blur (pixel-art)
bilinear  fast, soft
bicubic   sharper than bilinear
lanczos   sharpest, slight ringing — closest to LS's "Lanczos"
plus a CAS-style sharpen pass you can layer on any filter.
"""

from __future__ import annotations

import numpy as np

try:
    import cv2
    _HAS_CV2 = True
except ImportError:  # pragma: no cover
    cv2 = None
    _HAS_CV2 = False

if not _HAS_CV2:
    from PIL import Image

FILTERS = ("nearest", "bilinear", "bicubic", "lanczos")
SCALE_MODES = ("stretch", "aspect", "integer", "center")

_CV_INTERP = {
    # (up, down)
    "nearest": (cv2.INTER_NEAREST, cv2.INTER_NEAREST) if _HAS_CV2 else None,
    "bilinear": (cv2.INTER_LINEAR, cv2.INTER_AREA) if _HAS_CV2 else None,
    "bicubic": (cv2.INTER_CUBIC, cv2.INTER_AREA) if _HAS_CV2 else None,
    "lanczos": (cv2.INTER_LANCZOS4, cv2.INTER_AREA) if _HAS_CV2 else None,
}


def compute_dst_rect(src_w: int, src_h: int, out_w: int, out_h: int,
                     mode: str = "aspect") -> tuple[int, int, int, int]:
    """Return (x, y, w, h) where the scaled image lands inside the output."""
    if mode not in SCALE_MODES:
        raise ValueError(f"unknown mode {mode!r}; pick from {SCALE_MODES}")
    if mode == "stretch":
        return 0, 0, out_w, out_h

    if mode == "center":
        w, h = min(src_w, out_w), min(src_h, out_h)
        return (out_w - w) // 2, (out_h - h) // 2, w, h

    scale = min(out_w / src_w, out_h / src_h)
    if mode == "integer":
        scale = max(1.0, float(int(scale)))
        w, h = int(src_w * scale), int(src_h * scale)
    else:  # aspect
        w, h = max(1, int(src_w * scale)), max(1, int(src_h * scale))
    return (out_w - w) // 2, (out_h - h) // 2, w, h


def resize(frame_bgr: np.ndarray, w: int, h: int, filter_: str = "lanczos") -> np.ndarray:
    """Resize a BGR frame with the chosen filter (cv2 fast path, PIL fallback)."""
    if filter_ not in FILTERS:
        raise ValueError(f"unknown filter {filter_!r}; pick from {FILTERS}")
    fh, fw = frame_bgr.shape[:2]
    if (fw, fh) == (w, h):
        return frame_bgr
    if _HAS_CV2:
        up, down = _CV_INTERP[filter_]
        interp = up if (w * h >= fw * fh) else down
        return cv2.resize(frame_bgr, (w, h), interpolation=interp)
    from PIL import Image
    pil_filter = {"nearest": Image.NEAREST, "bilinear": Image.BILINEAR,
                  "bicubic": Image.BICUBIC, "lanczos": Image.LANCZOS}[filter_]
    img = Image.fromarray(frame_bgr[:, :, ::-1])  # BGR -> RGB
    return np.asarray(img.resize((w, h), pil_filter))[:, :, ::-1].copy()


def _box_blur_np(img: np.ndarray, r: int) -> np.ndarray:
    """Pure-numpy separable box blur via cumulative sums (int32 math)."""
    x = img.astype(np.int32)

    def blur1d(a, axis):
        a = np.moveaxis(a, axis, 0)
        pad = np.pad(a, ((r + 1, r),) + ((0, 0),) * (a.ndim - 1), mode="edge")
        c = np.cumsum(pad, axis=0)
        out = (c[2 * r + 1:] - c[: -(2 * r + 1)]) // (2 * r + 1)
        return np.moveaxis(out, 0, axis)

    return blur1d(blur1d(x, 0), 1)


def sharpen(frame_bgr: np.ndarray, amount: float = 0.35) -> np.ndarray:
    """CAS-ish unsharp mask. amount in [0..1]."""
    if amount <= 0:
        return frame_bgr
    if _HAS_CV2:
        blur = cv2.blur(frame_bgr, (5, 5))
        return cv2.addWeighted(frame_bgr, 1.0 + amount, blur, -amount, 0)
    blur = _box_blur_np(frame_bgr, 2)
    out = frame_bgr.astype(np.int32) + (amount * (frame_bgr.astype(np.int32) - blur))
    return np.clip(out, 0, 255).astype(np.uint8)


def scale_frame(frame_bgr: np.ndarray, out_w: int, out_h: int,
                mode: str = "aspect", filter_: str = "lanczos",
                sharpen_amount: float = 0.0, background: int = 0) -> np.ndarray:
    """Full pipeline: compute geometry, resize, paste onto a canvas of out size.

    Returns a new (out_h, out_w, 3) BGR array.
    """
    fh, fw = frame_bgr.shape[:2]
    x, y, w, h = compute_dst_rect(fw, fh, out_w, out_h, mode)
    scaled = resize(frame_bgr, w, h, filter_)
    if sharpen_amount > 0 and filter_ != "nearest":
        scaled = sharpen(scaled, sharpen_amount)
    if (w, h) == (out_w, out_h):
        return scaled
    canvas = np.full((out_h, out_w, 3), background, np.uint8)
    canvas[y:y + h, x:x + w] = scaled
    return canvas
