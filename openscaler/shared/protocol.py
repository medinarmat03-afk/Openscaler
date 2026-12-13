"""OpenScaler shared wire protocol.

Every message is a single JSON object:

    {
      "v": 1,                  # protocol version
      "type": "cmd",           # message type (see below)
      "id": "uuid4",           # correlation id (rsp echoes the cmd id)
      "ts": 1710000000.0,      # unix timestamp
      "payload": { ... }       # type-specific data
    }

Message types
-------------
hello    client -> server/relay   {"role": "pc"|"android", "channel": ..., "name": ...}
welcome  server/relay -> client   {"role": ..., "peers": [...]}
peer.*   relay -> client          {"role": ..., "name": ...}
cmd      controller -> agent      {"cmd": "set.filter", "args": {...}}
rsp      agent -> controller      {"ok": true, "result": {...}} / {"ok": false, "error": "..."}
evt      agent -> *               {"event": "status", "data": {...}}
preview  agent -> controller      {"mime": "image/jpeg", "b64": "..."}
ping/pong  keepalive

The PC agent only executes whitelisted commands (see PC_COMMANDS).
"""

from __future__ import annotations

import json
import time
import uuid

PROTOCOL_VERSION = 1

ROLES = ("pc", "android")

# ---------------------------------------------------------------------------
# Commands the PC agent will execute.  Anything else is rejected.
# ---------------------------------------------------------------------------
PC_COMMANDS = {
    # introspection
    "ping": "Liveness check; returns {'pong': true, 'stats': {...}}",
    "status": "Full status snapshot (stats, settings, target window).",
    # tuning
    "set.filter": "args: {'filter': 'nearest|bilinear|bicubic|lanczos'}",
    "set.framegen": "args: {'framegen': 'off|dup2x|blend2x|interp2x'}",
    "set.mode": "args: {'mode': 'stretch|aspect|integer|center'}",
    "set.fps": "args: {'fps': <int>}  output frame cap",
    "set.capture_fps": "args: {'fps': <int>}  capture rate",
    "toggle.framegen": "Cycle framegen mode (off -> dup2x -> blend2x -> interp2x).",
    "overlay.toggle_stats": "Show/hide the on-screen FPS/stats overlay.",
    # windows & profiles
    "window.list": "List top-level windows (hwnd, title, exe).",
    "window.attach": "args: {'hwnd': <int>} or {'exe': 'game.exe'} or {'title': 'substr'}",
    "profile.list": "List saved profiles.",
    "profile.apply": "args: {'name': 'profile-name'}",
    # media
    "preview": "Returns a base64 JPEG snapshot of the current scaled output.",
    # lifecycle
    "app.quit": "Shut the PC app down.",
}

FRAMEGEN_MODES = ("off", "dup2x", "blend2x", "interp2x")
FILTERS = ("nearest", "bilinear", "bicubic", "lanczos")
SCALE_MODES = ("stretch", "aspect", "integer", "center")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def make_msg(type_: str, payload: dict | None = None, msg_id: str | None = None, **extra) -> dict:
    msg = {
        "v": PROTOCOL_VERSION,
        "type": type_,
        "id": msg_id or str(uuid.uuid4()),
        "ts": time.time(),
    }
    if payload:
        msg["payload"] = payload
    msg.update(extra)
    return msg


def make_cmd(cmd: str, args: dict | None = None) -> dict:
    if not isinstance(cmd, str) or not cmd:
        raise ValueError("cmd must be a non-empty string")
    return make_msg("cmd", {"cmd": cmd, "args": args or {}})


def make_rsp(cmd_msg: dict, ok: bool, result: dict | None = None, error: str | None = None) -> dict:
    payload: dict = {"ok": bool(ok)}
    if result is not None:
        payload["result"] = result
    if error is not None:
        payload["error"] = str(error)
    return make_msg("rsp", payload, msg_id=cmd_msg.get("id"))


def encode(msg: dict) -> str:
    return json.dumps(msg, separators=(",", ":"))


def parse_msg(raw: str | bytes) -> dict:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    msg = json.loads(raw)
    if not isinstance(msg, dict):
        raise ValueError("message must be a JSON object")
    if "type" not in msg:
        raise ValueError("message missing 'type'")
    msg.setdefault("v", PROTOCOL_VERSION)
    msg.setdefault("id", str(uuid.uuid4()))
    return msg
