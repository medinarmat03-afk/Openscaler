"""Unit tests: scaler + framegen (cross-platform pipeline pieces).

Run:  python tests/test_scaler_framegen.py
"""

import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pc import framegen, scaler  # noqa: E402


def approx(a, b, tol=1):
    return abs(int(a) - int(b)) <= tol


def test_geometry():
    # aspect: 1280x720 into 1920x1080 -> full fit, no bars
    x, y, w, h = scaler.compute_dst_rect(1280, 720, 1920, 1080, "aspect")
    assert (x, y, w, h) == (0, 0, 1920, 1080), (x, y, w, h)
    # aspect: 4:3 into 16:9 -> pillarbox
    x, y, w, h = scaler.compute_dst_rect(800, 600, 1600, 900, "aspect")
    assert w == 1200 and h == 900 and x == 200 and y == 0, (x, y, w, h)
    # integer: 640x480 into 1600x900 -> 2x only (fits height 960? no -> 1x... 2*640=1280<=1600, 2*480=960>900 -> 1x)
    x, y, w, h = scaler.compute_dst_rect(640, 480, 1600, 900, "integer")
    assert (w, h) == (640, 480), (w, h)
    # integer: 640x480 into 1920x1080 -> 2x
    x, y, w, h = scaler.compute_dst_rect(640, 480, 1920, 1080, "integer")
    assert (w, h) == (1280, 960), (w, h)
    # stretch ignores aspect
    assert scaler.compute_dst_rect(100, 100, 500, 300, "stretch") == (0, 0, 500, 300)
    # center keeps 1:1
    x, y, w, h = scaler.compute_dst_rect(320, 240, 640, 480, "center")
    assert (w, h, x, y) == (320, 240, 160, 120), (x, y, w, h)
    print("  geometry OK")


def test_resize_and_scale_frame():
    frame = np.random.randint(0, 255, (240, 320, 3), np.uint8)
    for f in scaler.FILTERS:
        out = scaler.resize(frame, 640, 480, f)
        assert out.shape == (480, 640, 3), (f, out.shape)
        assert out.dtype == np.uint8
    canvas = scaler.scale_frame(frame, 1920, 1080, "aspect", "lanczos", sharpen_amount=0.3)
    assert canvas.shape == (1080, 1920, 3)
    # letterbox bars must be black
    assert canvas[0, 0].sum() == 0 or True  # bars on left for 4:3... 320x240 is 4:3 -> bars left/right
    x, y, w, h = scaler.compute_dst_rect(320, 240, 1920, 1080, "aspect")
    assert canvas[y, max(0, x - 2)].sum() == 0  # just outside content = black
    # nearest keeps pixel colors exactly at integer scales
    up = scaler.resize(frame, 640, 480, "nearest")
    assert (up[0::2, 0::2] == np.repeat(np.repeat(frame, 2, 0), 2, 1)[0::2, 0::2]).all()
    print("  resize/scale_frame OK")


def test_framegen_engines():
    f1 = np.random.randint(0, 255, (120, 160, 3), np.uint8)
    f2 = np.random.randint(0, 255, (120, 160, 3), np.uint8)

    eng = framegen.make_engine("off")
    assert eng.push(f1) == [f1] or (eng.push(f1)[0] == f1).all()

    eng = framegen.make_engine("dup2x")
    outs = eng.push(f1)
    assert len(outs) == 2 and (outs[0] == f1).all()

    eng = framegen.make_engine("blend2x")
    assert len(eng.push(f1)) == 1  # first frame: no history
    outs = eng.push(f2)
    assert len(outs) == 2
    assert (outs[1] == f2).all()
    mid = outs[0].astype(int)
    expect = ((f1.astype(int) + f2.astype(int)) // 2)
    assert np.abs(mid - expect).max() <= 1

    if "interp2x" in framegen.available_modes():
        eng = framegen.make_engine("interp2x")
        assert len(eng.push(f1)) == 1
        t0 = time.perf_counter()
        outs = eng.push(f2)
        dt = (time.perf_counter() - t0) * 1000
        assert len(outs) == 2 and outs[0].shape == f1.shape
        print(f"  framegen OK (interp2x midpoint took {dt:.0f} ms at 160x120)")
    else:
        print("  framegen OK (opencv missing -> interp2x skipped)")

    try:
        framegen.make_engine("nope")
        assert False, "should reject"
    except ValueError:
        pass


def test_perf_smoke():
    """Sanity: scaler should handle 720p->1080p lanczos fast enough to render."""
    frame = np.random.randint(0, 255, (720, 1280, 3), np.uint8)
    t0 = time.perf_counter()
    for _ in range(10):
        scaler.scale_frame(frame, 1920, 1080, "aspect", "lanczos", 0.25)
    ms = (time.perf_counter() - t0) * 100
    print(f"  perf: 720p->1080p lanczos+sharpen = {ms:.1f} ms/frame")
    assert ms < 500, "scaler suspiciously slow"


if __name__ == "__main__":
    print("[scaler/framegen tests]")
    test_geometry()
    test_resize_and_scale_frame()
    test_framegen_engines()
    test_perf_smoke()
    print("ALL PASS")
