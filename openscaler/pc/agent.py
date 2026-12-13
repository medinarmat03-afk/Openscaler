"""Control agent: exposes the PC app to LAN clients and/or the Track 3 relay.

Runs its own asyncio event loop in a background thread and calls into a
*controller* object (normally `main.App`) in a thread-safe way.

Controller contract — only the methods for commands you want to expose:

    controller.status()                -> dict
    controller.set_filter(name)        -> dict
    controller.set_framegen(mode)      -> dict
    controller.set_mode(mode)          -> dict
    controller.set_fps(fps)            -> dict
    controller.set_capture_fps(fps)    -> dict
    controller.toggle_framegen()       -> dict
    controller.toggle_stats()          -> dict
    controller.list_windows()          -> list[dict]
    controller.attach_window(**kw)     -> dict
    controller.list_profiles()         -> list[str]
    controller.apply_profile(name)     -> dict
    controller.preview_jpeg()          -> dict  {"mime","b64","w","h"}
    controller.quit()                  -> None

Everything here is cross-platform so it can be integration-tested on Linux
with a stub controller; the real controller needs Windows.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time

from shared import protocol

try:
    import websockets
    try:  # websockets >= 14: modern asyncio API
        from websockets.asyncio.client import connect as ws_connect
        from websockets.asyncio.server import serve as ws_serve
    except ImportError:  # older websockets: legacy API
        ws_connect, ws_serve = websockets.connect, websockets.serve
except ImportError:  # pragma: no cover
    websockets = None

log = logging.getLogger("openscaler.agent")

COMMAND_DISPATCH = {
    "ping": ("status", None),            # special-cased
    "status": ("status", None),
    "set.filter": ("set_filter", "filter"),
    "set.framegen": ("set_framegen", "framegen"),
    "set.mode": ("set_mode", "mode"),
    "set.fps": ("set_fps", "fps"),
    "set.capture_fps": ("set_capture_fps", "fps"),
    "toggle.framegen": ("toggle_framegen", None),
    "overlay.toggle_stats": ("toggle_stats", None),
    "window.list": ("list_windows", None),
    "window.attach": ("attach_window", None),   # kwargs spread
    "profile.list": ("list_profiles", None),
    "profile.apply": ("apply_profile", "name"),
    "preview": ("preview_jpeg", None),
    "app.quit": ("quit", None),
}


class Agent:
    def __init__(self, controller, listen_host: str | None = "127.0.0.1",
                 listen_port: int = 8765,
                 relay_url: str | None = None, channel: str = "default",
                 token: str = "", name: str = "pc"):
        if websockets is None:
            raise RuntimeError("agent needs 'websockets': pip install websockets")
        self.controller = controller
        self.listen_host = listen_host
        self.listen_port = listen_port
        self.relay_url = relay_url
        self.channel = channel
        self.token = token
        self.name = name
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self.connected_relays: list[str] = []
        self.last_activity = 0.0

    # ------------------------------------------------------------------ run
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="agent", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._loop and self._loop.is_running():
            async def _cancel_all():
                for task in asyncio.all_tasks(self._loop):
                    task.cancel()

            try:
                asyncio.run_coroutine_threadsafe(_cancel_all(), self._loop).result(timeout=3)
                self._loop.call_soon_threadsafe(self._loop.stop)
            except Exception:
                pass
        if self._thread:
            self._thread.join(timeout=3)

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._amain())
        except (asyncio.CancelledError, RuntimeError):
            pass  # normal shutdown
        except Exception:
            log.exception("agent loop crashed")
        finally:
            try:
                self._loop.run_until_complete(self._loop.shutdown_asyncgens())
            except Exception:
                pass
            self._loop.close()

    async def _amain(self) -> None:
        tasks = []
        if self.listen_host:
            server = await ws_serve(self._ws_handler, self.listen_host,
                                    self.listen_port, max_size=protocol.MAX_MSG if hasattr(protocol, "MAX_MSG") else 1 << 20)
            tasks.append(asyncio.create_task(server.wait_closed()))
            log.info("agent LAN server on ws://%s:%d", self.listen_host, self.listen_port)
        if self.relay_url:
            tasks.append(asyncio.create_task(self._relay_loop()))
        await asyncio.gather(*tasks)

    # ------------------------------------------------------------- handlers
    async def _ws_handler(self, ws) -> None:
        role = "direct"
        try:
            async for raw in ws:
                self.last_activity = time.time()
                try:
                    msg = protocol.parse_msg(raw)
                except Exception as exc:
                    await ws.send(protocol.encode(protocol.make_msg(
                        "rsp", {"ok": False, "error": f"bad message: {exc}"})))
                    continue
                if msg["type"] == "hello":
                    role = (msg.get("payload") or {}).get("role", "direct")
                    await ws.send(protocol.encode(protocol.make_msg(
                        "welcome", {"role": "pc", "channel": "lan",
                                    "peers": [{"role": role}]}, msg_id=msg["id"])))
                    continue
                if msg["type"] == "ping":
                    await ws.send(protocol.encode(protocol.make_msg("pong", msg_id=msg["id"])))
                    continue
                if msg["type"] == "cmd":
                    rsp = self._execute(msg)
                    await ws.send(protocol.encode(rsp))
        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception:
            log.exception("ws handler error (%s)", role)

    async def _relay_loop(self) -> None:
        """Outbound connection to the Track 3 relay, with auto-reconnect."""
        while True:
            try:
                async with ws_connect(self.relay_url, max_size=1 << 20) as ws:
                    await ws.send(protocol.encode(protocol.make_msg("hello", {
                        "role": "pc", "channel": self.channel,
                        "token": self.token, "name": self.name})))
                    log.info("connected to relay %s (channel %s)", self.relay_url, self.channel)
                    async for raw in ws:
                        self.last_activity = time.time()
                        try:
                            msg = protocol.parse_msg(raw)
                        except Exception:
                            continue
                        if msg["type"] == "cmd":
                            await ws.send(protocol.encode(self._execute(msg)))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("relay connection lost (%s); retrying in 5s", exc)
            try:
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                raise

    # ------------------------------------------------------------ execution
    def _execute(self, msg: dict) -> dict:
        payload = msg.get("payload") or {}
        cmd = payload.get("cmd", "")
        args = payload.get("args") or {}
        entry = COMMAND_DISPATCH.get(cmd)
        if entry is None:
            return protocol.make_rsp(msg, False, error=f"unknown command {cmd!r}; "
                                                       f"allowed: {sorted(COMMAND_DISPATCH)}")
        method_name, arg_key = entry
        method = getattr(self.controller, method_name, None)
        if method is None:
            return protocol.make_rsp(msg, False, error=f"controller lacks {method_name!r}")
        try:
            if cmd == "ping":
                result = {"pong": True, "stats": self.controller.status()}
            elif method_name == "attach_window":
                result = method(**args)
            elif arg_key is not None:
                result = method(args.get(arg_key))
            else:
                result = method()
            if cmd == "app.quit":
                result = {"bye": True}
            return protocol.make_rsp(msg, True, result=result if isinstance(result, dict) else {"result": result})
        except Exception as exc:
            log.exception("command %s failed", cmd)
            return protocol.make_rsp(msg, False, error=str(exc))
