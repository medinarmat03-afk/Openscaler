#!/usr/bin/env python3
"""OpenScaler PC app (Track 1) — entry point.

A Lossless Scaling–style scaler/framegen overlay for windowed apps on
Windows.  Ties together: capture -> framegen -> scaler -> overlay, plus
global hotkeys, per-game profiles and the remote-control agent.

Usage (on the PC):

    python main.py --list-windows
    python main.py --attach notepad.exe
    python main.py --attach "My Game" --mode aspect --filter lanczos --framegen interp2x
    python main.py --config config.json
    python main.py --attach game.exe --relay wss://relay.example.com:8765 --channel home --token SECRET

All processing state lives in the App class, which doubles as the controller
the agent (pc/agent.py) calls into.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared import protocol           # noqa: E402
from pc import framegen, scaler, win32  # noqa: E402
from pc.profiles import ProfileStore  # noqa: E402

DEFAULT_CONFIG = {
    "target": {"exe": None, "title": None, "hwnd": None},
    "out": {"width": None, "height": None, "mode": "aspect", "filter": "lanczos",
            "sharpen": 0.25, "out_fps": 60},
    "capture_fps": 60,
    "framegen": "off",
    "overlay": {"click_through": False, "show_stats": True},
    "agent": {"listen_host": "127.0.0.1", "listen_port": 8765,
              "relay_url": None, "channel": "default", "token": ""},
    "profiles_dir": "profiles",
}


def deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class App:
    """Controller: owns state, threads and the pipeline."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.lock = threading.RLock()
        self.filter = cfg["out"]["filter"]
        self.mode = cfg["out"]["mode"]
        self.framegen_mode = cfg["framegen"]
        self.out_fps = cfg["out"]["out_fps"]
        self.capture_fps = cfg["capture_fps"]
        self.sharpen = cfg["out"].get("sharpen", 0.0)
        self.passthrough = False
        self.stats_visible = cfg["overlay"].get("show_stats", True)

        sw, sh = win32.screen_size() if win32.IS_WINDOWS else (1920, 1080)
        self.out_w = cfg["out"].get("width") or sw
        self.out_h = cfg["out"].get("height") or sh

        self.target_hwnd = None
        self.target_info: dict = {}
        self.capture = None
        self.overlay = None
        try:
            self.engine = framegen.make_engine(self.framegen_mode)
        except Exception:
            self.framegen_mode = "off"
            self.engine = framegen.make_engine("off")

        self.profiles = ProfileStore(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                  cfg.get("profiles_dir", "profiles")))
        self._pipeline_thread: threading.Thread | None = None
        self._running = False
        self.out_fps_actual = 0.0
        self.latency_ms = 0.0

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        from pc.capture import CaptureSource
        from pc.overlay import Overlay, OverlayConfig
        from pc.hotkeys import HotkeyManager
        from pc.agent import Agent

        t = self.cfg["target"]
        hwnd = win32.find_window(exe=t.get("exe"), title=t.get("title"), hwnd=t.get("hwnd"))
        if not hwnd:
            raise SystemExit("Target window not found. Use --list-windows to discover targets.")
        self._attach_hwnd(hwnd)

        self.capture = CaptureSource(hwnd=hwnd)
        self.capture.start(self.capture_fps)

        ov_cfg = OverlayConfig(self.out_w, self.out_h,
                               click_through=self.cfg["overlay"].get("click_through", False),
                               show_stats=self.stats_visible, out_fps=self.out_fps)
        self.overlay = Overlay(ov_cfg, target_hwnd=hwnd)
        self.overlay.start()

        self._running = True
        self._pipeline_thread = threading.Thread(target=self._pipeline, name="pipeline", daemon=True)
        self._pipeline_thread.start()

        hk = HotkeyManager()
        hk.bind("toggle_passthrough", lambda: self.toggle_passthrough())
        hk.bind("cycle_framegen", lambda: self.toggle_framegen())
        hk.bind("cycle_filter", lambda: self.cycle_filter())
        hk.bind("cycle_mode", lambda: self.cycle_mode())
        hk.bind("toggle_stats", lambda: self.toggle_stats())
        hk.start()

        ag = self.cfg["agent"]
        agent = Agent(self,
                      listen_host=ag.get("listen_host") or None,
                      listen_port=int(ag.get("listen_port", 8765)),
                      relay_url=ag.get("relay_url") or None,
                      channel=ag.get("channel", "default"),
                      token=ag.get("token", ""),
                      name=ag.get("name", "pc"))
        agent.start()

        print(f"[openScaler] attached to hwnd={hwnd} ({self.target_info.get('title')})")
        print(f"[openScaler] output {self.out_w}x{self.out_h} @{self.out_fps}fps  "
              f"filter={self.filter} framegen={self.framegen_mode} mode={self.mode}")
        if ag.get("relay_url"):
            print(f"[openScaler] relay: {ag['relay_url']} channel={ag['channel']}")
        else:
            print(f"[openScaler] LAN agent on ws://{ag.get('listen_host')}:{ag.get('listen_port')}")
        print("[openScaler] hotkeys: Ctrl+Alt+S/F/L/M/P   Ctrl+C to quit")

        try:
            while self._running:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            self.quit()
            hk.stop()
            agent.stop()
            self._running = False
            if self._pipeline_thread:
                self._pipeline_thread.join(timeout=2)
            self.capture.stop()
            self.overlay.stop()

    def _attach_hwnd(self, hwnd: int) -> None:
        with self.lock:
            self.target_hwnd = hwnd
            x, y, w, h = win32.window_rect(hwnd)
            self.target_info = {"hwnd": int(hwnd),
                                "title": next((w2["title"] for w2 in win32.enum_top_windows()
                                               if w2["hwnd"] == hwnd), ""),
                                "exe": win32.process_exe(hwnd),
                                "rect": [x, y, w, h]}

    # ------------------------------------------------------------- pipeline
    def _pipeline(self) -> None:
        """capture latest -> framegen -> scale -> overlay.submit"""
        last_ts = 0.0
        fps_frames = 0
        fps_t = time.perf_counter()
        while self._running:
            frame, ts = self.capture.latest()
            if frame is None or ts == last_ts:
                time.sleep(0.002)
                continue
            t0 = time.perf_counter()
            last_ts = ts
            with self.lock:
                eng = self.engine
                filt, mode, sharp = self.filter, self.mode, self.sharpen
                passthrough = self.passthrough

            outs = eng.push(frame)
            for out_frame in outs:
                if passthrough:
                    scaled = scaler.resize(out_frame, self.out_w, self.out_h, "nearest")
                else:
                    scaled = scaler.scale_frame(out_frame, self.out_w, self.out_h,
                                                mode=mode, filter_=filt,
                                                sharpen_amount=sharp)
                self.overlay.submit(scaled)

            self.latency_ms = (time.perf_counter() - t0) * 1000.0
            fps_frames += 1
            now = time.perf_counter()
            if now - fps_t >= 1.0:
                self.out_fps_actual = fps_frames / (now - fps_t)
                fps_frames, fps_t = 0, now
                self._update_stats()

    def _update_stats(self) -> None:
        if not self.overlay:
            return
        with self.lock:
            fg = self.framegen_mode
        text = (f"OpenScaler  out {self.out_fps_actual:.1f} fps (cap {self.out_fps})\n"
                f"capture {self.capture.fps_actual:.1f} fps  pipeline {self.latency_ms:.1f} ms\n"
                f"filter {self.filter}  mode {self.mode}  framegen {fg}\n"
                f"target {self.target_info.get('exe') or self.target_info.get('title')}")
        self.overlay.set_stats(text)

    # ------------------------------------------------- controller interface
    def status(self) -> dict:
        with self.lock:
            return {
                "target": self.target_info,
                "filter": self.filter,
                "mode": self.mode,
                "framegen": self.framegen_mode,
                "out_fps_cap": self.out_fps,
                "out_fps": round(self.out_fps_actual, 1),
                "capture_fps": round(self.capture.fps_actual, 1) if self.capture else 0,
                "latency_ms": round(self.latency_ms, 2),
                "output": [self.out_w, self.out_h],
                "passthrough": self.passthrough,
                "stats_visible": self.stats_visible,
                "commands": sorted(protocol.PC_COMMANDS),
            }

    def set_filter(self, name):
        if name not in protocol.FILTERS:
            raise ValueError(f"filter must be one of {protocol.FILTERS}")
        with self.lock:
            self.filter = name
        self._update_stats()
        return {"filter": name}

    def set_framegen(self, mode):
        if mode not in framegen.FRAMEGEN_MODES:
            raise ValueError(f"framegen must be one of {framegen.FRAMEGEN_MODES}")
        with self.lock:
            self.framegen_mode = mode
            self.engine = framegen.make_engine(mode)
        self._update_stats()
        return {"framegen": mode}

    def set_mode(self, mode):
        if mode not in scaler.SCALE_MODES:
            raise ValueError(f"mode must be one of {scaler.SCALE_MODES}")
        with self.lock:
            self.mode = mode
        self._update_stats()
        return {"mode": mode}

    def set_fps(self, fps):
        self.out_fps = max(1, min(240, int(fps)))
        if self.overlay:
            self.overlay.set_out_fps(self.out_fps)
        return {"out_fps": self.out_fps}

    def set_capture_fps(self, fps):
        self.capture_fps = max(1, min(240, int(fps)))
        if self.capture:
            self.capture.set_capture_fps(self.capture_fps)
        return {"capture_fps": self.capture_fps}

    def toggle_framegen(self):
        order = list(framegen.FRAMEGEN_MODES)
        with self.lock:
            nxt = order[(order.index(self.framegen_mode) + 1) % len(order)]
        return self.set_framegen(nxt)

    def cycle_filter(self):
        order = list(protocol.FILTERS)
        with self.lock:
            nxt = order[(order.index(self.filter) + 1) % len(order)]
        return self.set_filter(nxt)

    def cycle_mode(self):
        order = list(scaler.SCALE_MODES)
        with self.lock:
            nxt = order[(order.index(self.mode) + 1) % len(order)]
        return self.set_mode(nxt)

    def toggle_stats(self):
        self.stats_visible = not self.stats_visible
        if self.overlay:
            self.overlay.cfg.show_stats = self.stats_visible
        return {"stats_visible": self.stats_visible}

    def toggle_passthrough(self):
        with self.lock:
            self.passthrough = not self.passthrough
        return {"passthrough": self.passthrough}

    def list_windows(self):
        return win32.enum_top_windows()

    def attach_window(self, hwnd=None, exe=None, title=None):
        found = win32.find_window(exe=exe, title=title, hwnd=hwnd)
        if not found:
            raise ValueError("no matching window")
        self._attach_hwnd(found)
        # restart capture against the new target
        if self.capture:
            self.capture.stop()
            from pc.capture import CaptureSource
            self.capture = CaptureSource(hwnd=found)
            self.capture.start(self.capture_fps)
        if self.overlay:
            self.overlay.target_hwnd = found
        name = self.profiles.match(self.target_info.get("exe"), self.target_info.get("title"))
        applied = self.apply_profile(name) if name else None
        return {"attached": self.target_info, "profile": applied}

    def list_profiles(self):
        return {"profiles": self.profiles.list()}

    def apply_profile(self, name):
        p = self.profiles.load(name)
        result = {"profile": name, "applied": {}}
        if "filter" in p:
            result["applied"].update(self.set_filter(p["filter"]))
        if "framegen" in p:
            result["applied"].update(self.set_framegen(p["framegen"]))
        if "mode" in p:
            result["applied"].update(self.set_mode(p["mode"]))
        if "out_fps" in p:
            result["applied"].update(self.set_fps(p["out_fps"]))
        if "capture_fps" in p:
            result["applied"].update(self.set_capture_fps(p["capture_fps"]))
        return result

    def preview_jpeg(self):
        """Small JPEG of the current scaled output for the Android client."""
        from PIL import Image
        with self.lock:
            frame = self.capture.latest()[0] if self.capture else None
        if frame is None:
            raise RuntimeError("no frame captured yet")
        small = scaler.resize(frame, 480, max(1, int(480 * frame.shape[0] / frame.shape[1])),
                              "bilinear")
        img = Image.fromarray(small[:, :, ::-1])
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70)
        return {"mime": "image/jpeg", "w": small.shape[1], "h": small.shape[0],
                "b64": base64.b64encode(buf.getvalue()).decode()}

    def quit(self):
        self._running = False


# ---------------------------------------------------------------------------
def load_config(path: str | None, args) -> dict:
    cfg = DEFAULT_CONFIG
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            cfg = deep_merge(cfg, json.load(fh))
    # CLI overrides
    if args.exe:
        cfg["target"]["exe"] = args.exe
    if args.title:
        cfg["target"]["title"] = args.title
    if args.hwnd:
        cfg["target"]["hwnd"] = args.hwnd
    if args.filter:
        cfg["out"]["filter"] = args.filter
    if args.mode:
        cfg["out"]["mode"] = args.mode
    if args.framegen:
        cfg["framegen"] = args.framegen
    if args.out_fps:
        cfg["out"]["out_fps"] = args.out_fps
    if args.capture_fps:
        cfg["capture_fps"] = args.capture_fps
    if args.relay:
        cfg["agent"]["relay_url"] = args.relay
        cfg["agent"]["channel"] = args.channel
        cfg["agent"]["token"] = args.token
    if args.listen_port:
        cfg["agent"]["listen_port"] = args.listen_port
    return cfg


def main() -> None:
    ap = argparse.ArgumentParser(description="OpenScaler PC app (Track 1)")
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__), "config.json"))
    ap.add_argument("--list-windows", action="store_true")
    ap.add_argument("--attach", dest="exe", help="exe name of the game/window, e.g. game.exe")
    ap.add_argument("--title", help="window title substring")
    ap.add_argument("--hwnd", type=int, help="raw window handle")
    ap.add_argument("--filter", choices=protocol.FILTERS)
    ap.add_argument("--mode", choices=scaler.SCALE_MODES)
    ap.add_argument("--framegen", choices=framegen.FRAMEGEN_MODES)
    ap.add_argument("--out-fps", type=int)
    ap.add_argument("--capture-fps", type=int)
    ap.add_argument("--relay", help="relay websocket URL (Track 3), e.g. wss://host:8765")
    ap.add_argument("--channel", default="default")
    ap.add_argument("--token", default="")
    ap.add_argument("--listen-port", type=int, help="LAN agent port (default 8765)")
    args = ap.parse_args()

    if not win32.IS_WINDOWS:
        raise SystemExit("The PC app runs on Windows only. "
                         "Relay (relay/server.py) and the Android client run anywhere.")

    if args.list_windows:
        for w in win32.enum_top_windows():
            print(f"  hwnd={w['hwnd']:<12} {w['exe'] or '?':<28} {w['title'][:60]}")
        return

    cfg = load_config(args.config, args)
    if not any(cfg["target"].values()):
        raise SystemExit("No target window. Use --attach exe | --title substr | --hwnd N "
                         "(or set 'target' in config.json).")
    App(cfg).run()


if __name__ == "__main__":
    main()
