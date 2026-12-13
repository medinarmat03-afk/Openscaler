#!/usr/bin/env python3
"""OpenScaler Android remote control (Track 2).

Runs in Termux (python.org / F-Droid build) and talks to the PC agent either
directly on the LAN or through the Track 3 relay.  Same JSON protocol as
everything else, over WebSockets.

Examples (inside Termux):

    python client.py --direct ws://192.168.1.10:8765 status
    python client.py --direct ws://192.168.1.10:8765 set filter lanczos
    python client.py --relay wss://relay.example.com:8765 --channel home --token SECRET toggle framegen
    python client.py --relay ... preview shot.jpg
    python client.py --relay ... watch
    python client.py --relay ... attach game.exe
    python client.py launch com.game/.MainActivity        # via Shizuku rish
    python client.py stretch 2400x1080                    # true-stretch phone display
    python client.py stretch-reset
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from shared import protocol  # noqa: E402

try:
    import websockets
    try:  # websockets >= 14: modern asyncio API
        from websockets.asyncio.client import connect as ws_connect
    except ImportError:  # older websockets: legacy API
        ws_connect = websockets.connect
except ImportError:
    print("This client needs 'websockets':  pip install websockets", file=sys.stderr)
    raise SystemExit(1)

CONFIG_PATHS = [
    os.path.expanduser("~/.openscaler/config.json"),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_config.json"),
]


def load_config() -> dict:
    for p in CONFIG_PATHS:
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as fh:
                return json.load(fh)
    return {}


class Client:
    def __init__(self, url: str, channel: str = "default", token: str = "", timeout: float = 15.0):
        self.url = url
        self.channel = channel
        self.token = token
        self.timeout = timeout

    async def _connect(self):
        ws = await asyncio.wait_for(ws_connect(self.url), self.timeout)
        await ws.send(protocol.encode(protocol.make_msg("hello", {
            "role": "android", "channel": self.channel,
            "token": self.token, "name": "android"})))
        raw = await asyncio.wait_for(ws.recv(), self.timeout)
        hello = protocol.parse_msg(raw)
        if hello["type"] != "welcome":
            raise RuntimeError(f"unexpected greeting: {hello['type']}")
        return ws

    async def send_cmd(self, cmd: str, args: dict | None = None) -> dict:
        ws = await self._connect()
        try:
            msg = protocol.make_cmd(cmd, args)
            await ws.send(protocol.encode(msg))
            deadline = time.time() + self.timeout
            while time.time() < deadline:
                raw = await asyncio.wait_for(ws.recv(), max(1.0, deadline - time.time()))
                m = protocol.parse_msg(raw)
                if m["type"] == "rsp" and m.get("id") == msg["id"]:
                    return m
            raise TimeoutError("no response from PC agent")
        finally:
            await ws.close()

    async def watch(self) -> None:
        ws = await self._connect()
        try:
            print(f"[watching {self.url} - Ctrl+C to stop]")
            async for raw in ws:
                m = protocol.parse_msg(raw)
                t = time.strftime("%H:%M:%S")
                if m["type"] == "evt":
                    print(f"[{t}] event {json.dumps(m.get('payload', {}), separators=(',', ':'))}")
                elif m["type"] == "peer.join":
                    print(f"[{t}] peer joined: {m.get('payload')}")
                elif m["type"] == "peer.leave":
                    print(f"[{t}] peer left: {m.get('payload')}")
        finally:
            await ws.close()

    async def preview(self, out_path: str) -> None:
        rsp = await self.send_cmd("preview")
        pl = (rsp.get("payload") or {})
        if not pl.get("ok"):
            raise RuntimeError(pl.get("error", "preview failed"))
        data = pl["result"]
        with open(out_path, "wb") as fh:
            fh.write(base64.b64decode(data["b64"]))
        print(f"saved {out_path} ({data['w']}x{data['h']} jpeg)")


# ---------------------------------------------------------------------------
# Shizuku / rish helpers (privileged phone control, optional)
# ---------------------------------------------------------------------------
RISH = os.path.expanduser("~/bin/rish")


def rish(command: str) -> str:
    """Run a shell command with Shizuku privileges via rish."""
    if not os.path.exists(RISH):
        raise SystemExit(
            "rish not found. Install the Shizuku app (F-Droid/github) and copy "
            "its 'rish' script to ~/bin/rish (see android/README.md).")
    out = subprocess.run([RISH, "-c", command], capture_output=True, text=True)
    return out.stdout + out.stderr


def main() -> None:
    cfg = load_config()
    ap = argparse.ArgumentParser(description="OpenScaler Android client (Track 2)")
    ap.add_argument("--direct", metavar="WS_URL",
                    help="direct LAN URL, e.g. ws://192.168.1.10:8765")
    ap.add_argument("--relay", metavar="WSS_URL",
                    help="relay URL (Track 3), e.g. wss://relay.example.com:8765")
    ap.add_argument("--channel", default=cfg.get("channel", "default"))
    ap.add_argument("--token", default=cfg.get("token", ""))
    ap.add_argument("--timeout", type=float, default=15.0)

    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    sub.add_parser("watch")
    p = sub.add_parser("set"); p.add_argument("what", choices=["filter", "framegen", "shadercancel", "mode", "fps", "capture_fps"]); p.add_argument("value")
    sub.add_parser("toggle").add_argument("what", choices=["framegen", "shadercancel", "stats"])
    sub.add_parser("attach").add_argument("target")
    sub.add_parser("profile").add_argument("name")
    sub.add_parser("windows")
    sub.add_parser("preview").add_argument("out", nargs="?", default="preview.jpg")
    sub.add_parser("quit")
    # local (on-phone) commands
    sub.add_parser("launch").add_argument("component", help="e.g. com.game/.MainActivity")
    sub.add_parser("stretch").add_argument("size", help="true stretch: force display WxH, e.g. 2400x1080")
    sub.add_parser("stretch-reset")
    sub.add_parser("density").add_argument("dpi", type=int, help="e.g. 420")
    sub.add_parser("density-reset")
    sub.add_parser("brightness").add_argument("level", type=int, help="0-255")
    sub.add_parser("shell").add_argument("cmd", help="raw rish command")

    args = ap.parse_args()

    # -- on-phone commands (no PC connection needed) -------------------------
    if args.action == "launch":
        print(rish(f"am start -n {args.component}")); return
    if args.action == "stretch":
        w, h = args.size.lower().split("x")
        print(rish(f"wm size {int(w)}x{int(h)}")); return
    if args.action == "stretch-reset":
        print(rish("wm size reset")); return
    if args.action == "density":
        print(rish(f"wm density {max(72, min(960, args.dpi))}")); return
    if args.action == "density-reset":
        print(rish("wm density reset")); return
    if args.action == "brightness":
        print(rish(f"settings put system screen_brightness {max(0, min(255, args.level))}")); return
    if args.action == "shell":
        print(rish(args.cmd)); return

    # -- remote commands ----------------------------------------------------
    url = args.direct or args.relay
    if not url:
        raise SystemExit("give --direct ws://PC-IP:8765  or  --relay wss://host:8765")
    if args.relay and not args.token:
        raise SystemExit("--relay needs --token (or set it in client_config.json)")
    c = Client(url, channel=args.channel, token=args.token, timeout=args.timeout)

    async def run():
        if args.action == "status":
            print(json.dumps((await c.send_cmd("status"))["payload"], indent=2))
        elif args.action == "watch":
            await c.watch()
        elif args.action == "set":
            key = {"fps": "fps", "capture_fps": "fps"}.get(args.what, args.what)
            value = int(args.value) if args.what in ("fps", "capture_fps") else args.value
            print(json.dumps((await c.send_cmd(f"set.{args.what}", {key: value}))["payload"], indent=2))
        elif args.action == "toggle":
            cmd = {"framegen": "toggle.framegen",
                   "shadercancel": "toggle.shadercancel",
                   "stats": "overlay.toggle_stats"}[args.what]
            print(json.dumps((await c.send_cmd(cmd))["payload"], indent=2))
        elif args.action == "attach":
            kw = {"exe": args.target} if "." in args.target else {"title": args.target}
            print(json.dumps((await c.send_cmd("window.attach", kw))["payload"], indent=2))
        elif args.action == "profile":
            print(json.dumps((await c.send_cmd("profile.apply", {"name": args.name}))["payload"], indent=2))
        elif args.action == "windows":
            for w in (await c.send_cmd("window.list"))["payload"].get("result", {}).get("result", []):
                print(f"  hwnd={w['hwnd']:<12} {w['exe'] or '?':<28} {w['title'][:50]}")
        elif args.action == "preview":
            await c.preview(args.out)
        elif args.action == "quit":
            print(json.dumps((await c.send_cmd("app.quit"))["payload"], indent=2))

    asyncio.run(run())


if __name__ == "__main__":
    main()
