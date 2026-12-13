#!/usr/bin/env python3
"""OpenScaler self-hosted relay (Track 3).

A tiny message broker that pairs the PC agent with Android controllers when
they are NOT on the same LAN.  Also exposes a minimal HTTP API so automation
apps that cannot speak WebSockets (e.g. MacroDroid's free tier) can still
send commands.

Both services are dependency-free beyond `websockets` (and only for the WS
port; the HTTP API uses raw asyncio streams).

Environment / CLI
-----------------
  --host 0.0.0.0           bind address (default 0.0.0.0)
  --port 8765              websocket port
  --http-port 8080         HTTP API port (0 disables)
  --token SECRET           shared secret (or env OPENSCALER_TOKEN)
  --tls-cert/--tls-key     enable wss directly (or put Caddy/nginx in front)

HTTP API
--------
  POST /api/cmd      {"channel","token","cmd","args"}  -> injects a cmd to the PC
  GET  /api/status?channel=&token=                     -> last known PC status
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import os
import secrets
import sys
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from shared import protocol  # noqa: E402

try:
    import websockets
    try:  # websockets >= 14: modern asyncio API
        from websockets.asyncio.server import serve as ws_serve
    except ImportError:  # older websockets: legacy API
        from websockets.server import serve as ws_serve
except ImportError:  # pragma: no cover
    print("This program needs the 'websockets' package:  pip install websockets", file=sys.stderr)
    raise SystemExit(1)

log = logging.getLogger("openscaler.relay")

MAX_MSG_BYTES = 1 << 20  # 1 MiB
HEARTBEAT_S = 30


class Peer:
    __slots__ = ("ws", "role", "name", "channel")

    def __init__(self, ws, role: str, name: str, channel: str):
        self.ws = ws
        self.role = role
        self.name = name
        self.channel = channel


class Hub:
    """Channels of peers; forwards everything except 'hello' to the others."""

    def __init__(self, token: str):
        self.token = token
        self.channels: dict[str, set[Peer]] = {}
        self.last_status: dict[str, dict] = {}
        self.last_cmd_rsp: dict[str, dict] = {}

    # -- channel bookkeeping -------------------------------------------------
    def join(self, peer: Peer) -> list[Peer]:
        ch = self.channels.setdefault(peer.channel, set())
        others = list(ch)
        ch.add(peer)
        log.info("join channel=%s role=%s name=%s peers=%d", peer.channel, peer.role, peer.name, len(ch))
        return others

    def leave(self, peer: Peer) -> None:
        ch = self.channels.get(peer.channel)
        if not ch:
            return
        ch.discard(peer)
        if not ch:
            self.channels.pop(peer.channel, None)
        log.info("leave channel=%s role=%s name=%s", peer.channel, peer.role, peer.name)

    def peers(self, channel: str) -> list[Peer]:
        return list(self.channels.get(channel, ()))

    def peers_of_role(self, channel: str, role: str) -> list[Peer]:
        return [p for p in self.peers(channel) if p.role == role]

    async def broadcast(self, sender: Peer, raw: str) -> None:
        for peer in self.peers(sender.channel):
            if peer is sender:
                continue
            try:
                await peer.ws.send(raw)
            except Exception:
                pass

    def note_status(self, channel: str, msg: dict) -> None:
        payload = msg.get("payload") or {}
        if payload.get("event") == "status":
            self.last_status[channel] = {"ts": time.time(), "data": payload.get("data", {})}

    def note_rsp(self, channel: str, msg: dict) -> None:
        self.last_cmd_rsp[channel] = {"ts": time.time(), "msg": msg}


class Relay:
    def __init__(self, hub: Hub, http_port: int):
        self.hub = hub
        self.http_port = http_port

    # -- websocket side ------------------------------------------------------
    async def ws_handler(self, ws) -> None:
        peer: Peer | None = None
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=15)
            msg = protocol.parse_msg(raw)
            if msg["type"] != "hello":
                await ws.close(1008, "expected hello")
                return
            pl = msg.get("payload") or {}
            token = pl.get("token", "")
            if not secrets.compare_digest(str(token), self.hub.token):
                await ws.close(1008, "bad token")
                log.warning("auth failure from %s", ws.remote_address)
                return
            role = pl.get("role", "")
            if role not in protocol.ROLES:
                await ws.close(1008, "bad role")
                return
            channel = str(pl.get("channel") or "default")
            name = str(pl.get("name") or role)
            peer = Peer(ws, role, name, channel)
            others = self.hub.join(peer)

            await ws.send(protocol.encode(protocol.make_msg(
                "welcome",
                {"role": role, "channel": channel,
                 "peers": [{"role": o.role, "name": o.name} for o in others]},
                msg_id=msg["id"],
            )))
            for other in others:
                try:
                    await other.ws.send(protocol.encode(protocol.make_msg(
                        "peer.join", {"role": role, "name": name})))
                except Exception:
                    pass

            async for raw in ws:
                if len(raw) > MAX_MSG_BYTES:
                    await ws.close(1009, "too big")
                    return
                try:
                    msg = protocol.parse_msg(raw)
                except Exception as exc:
                    log.warning("bad message: %s", exc)
                    continue
                if msg["type"] == "hello":
                    continue
                if msg["type"] == "ping":
                    await ws.send(protocol.encode(
                        protocol.make_msg("pong", msg_id=msg["id"])))
                    continue
                # cache interesting traffic for the HTTP API
                if msg["type"] == "evt":
                    self.hub.note_status(peer.channel, msg)
                elif msg["type"] == "rsp":
                    self.hub.note_rsp(peer.channel, msg)
                await self.hub.broadcast(peer, raw)
        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
            pass
        except Exception:
            log.exception("ws handler error")
        finally:
            if peer is not None:
                self.hub.leave(peer)
                leave = protocol.encode(protocol.make_msg(
                    "peer.leave", {"role": peer.role, "name": peer.name}))
                for other in self.hub.peers(peer.channel):
                    try:
                        await other.ws.send(leave)
                    except Exception:
                        pass

    # -- minimal HTTP API (for MacroDroid & curl) ----------------------------
    async def http_handler(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request_line = await asyncio.wait_for(reader.readline(), 10)
            parts = request_line.decode("latin-1", "replace").split()
            if len(parts) < 2:
                self._http_reply(writer, 400, {"ok": False, "error": "bad request"})
                return
            method, target = parts[0].upper(), parts[1]
            headers: dict[str, str] = {}
            while True:
                line = await asyncio.wait_for(reader.readline(), 10)
                if line in (b"\r\n", b"\n", b""):
                    break
                if b":" in line:
                    k, v = line.decode("latin-1", "replace").split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            body = b""
            length = int(headers.get("content-length", "0") or "0")
            if 0 < length <= 65536:
                body = await reader.readexactly(length)

            path = target.split("?", 1)[0]
            query = {}
            if "?" in target:
                for kv in target.split("?", 1)[1].split("&"):
                    if "=" in kv:
                        k, v = kv.split("=", 1)
                        query[k] = v

            if method == "GET" and path in ("/", "/health"):
                self._http_reply(writer, 200, {"ok": True, "service": "openscaler-relay",
                                               "channels": len(self.hub.channels)})
                return

            if method == "GET" and path == "/api/status":
                if not self._auth_query(query):
                    self._http_reply(writer, 403, {"ok": False, "error": "bad token"})
                    return
                ch = query.get("channel", "default")
                self._http_reply(writer, 200, {"ok": True, **self.hub.last_status.get(ch, {"ts": None, "data": {}})})
                return

            if method == "POST" and path in ("/api/cmd", "/api/status"):
                try:
                    data = json.loads(body or b"{}")
                except Exception:
                    self._http_reply(writer, 400, {"ok": False, "error": "bad json"})
                    return
                if not secrets.compare_digest(str(data.get("token", "")), self.hub.token):
                    self._http_reply(writer, 403, {"ok": False, "error": "bad token"})
                    return
                ch = str(data.get("channel") or "default")
                targets = self.hub.peers_of_role(ch, "pc")
                if not targets:
                    self._http_reply(writer, 503, {"ok": False, "error": "no PC agent connected on that channel"})
                    return
                cmd = data.get("cmd") or data.get("command") or "status"
                args = data.get("args") or {}
                msg = protocol.make_msg("cmd", {"cmd": str(cmd), "args": args})
                raw = protocol.encode(msg)
                for t in targets:
                    try:
                        await t.ws.send(raw)
                    except Exception:
                        pass
                self._http_reply(writer, 200, {"ok": True, "id": msg["id"], "delivered": len(targets)})
                return

            self._http_reply(writer, 404, {"ok": False, "error": "not found"})
        except Exception as exc:
            log.warning("http error: %s", exc)
            try:
                self._http_reply(writer, 500, {"ok": False, "error": "internal"})
            except Exception:
                pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    def _auth_query(self, query: dict) -> bool:
        return secrets.compare_digest(str(query.get("token", "")), self.hub.token)

    @staticmethod
    def _http_reply(writer: asyncio.StreamWriter, status: int, obj: dict) -> None:
        reason = {200: "OK", 400: "Bad Request", 403: "Forbidden",
                  404: "Not Found", 500: "Internal Server Error",
                  503: "Service Unavailable"}.get(status, "OK")
        body = json.dumps(obj).encode()
        head = (f"HTTP/1.1 {status} {reason}\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n"
                f"Access-Control-Allow-Origin: *\r\n"
                f"Connection: close\r\n\r\n")
        writer.write(head.encode() + body)

    # -- run -----------------------------------------------------------------
    async def run(self, host: str, port: int, ssl_ctx=None) -> None:
        async with ws_serve(self.ws_handler, host, port, max_size=MAX_MSG_BYTES,
                            ping_interval=HEARTBEAT_S, ping_timeout=HEARTBEAT_S, ssl=ssl_ctx):
            log.info("websocket relay listening on ws%s://%s:%d",
                     "s" if ssl_ctx else "", host, port)
            if self.http_port:
                server = await asyncio.start_server(self.http_handler, host, self.http_port)
                log.info("HTTP API listening on http://%s:%d", host, self.http_port)
                async with server:
                    await asyncio.Future()  # run forever
            else:
                await asyncio.Future()


def main() -> None:
    ap = argparse.ArgumentParser(description="OpenScaler relay server")
    ap.add_argument("--host", default=os.environ.get("OPENSCALER_HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("OPENSCALER_PORT", "8765")))
    ap.add_argument("--http-port", type=int, default=int(os.environ.get("OPENSCALER_HTTP_PORT", "8080")))
    ap.add_argument("--token", default=os.environ.get("OPENSCALER_TOKEN", ""))
    ap.add_argument("--tls-cert", default=os.environ.get("OPENSCALER_TLS_CERT", ""))
    ap.add_argument("--tls-key", default=os.environ.get("OPENSCALER_TLS_KEY", ""))
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    token = args.token or secrets.token_hex(24)
    if not args.token:
        log.warning("no --token given; generated one: %s", token)

    ssl_ctx = None
    if args.tls_cert and args.tls_key:
        import ssl
        ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ssl_ctx.load_cert_chain(args.tls_cert, args.tls_key)

    relay = Relay(Hub(token), args.http_port)
    try:
        asyncio.run(relay.run(args.host, args.port, ssl_ctx))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
