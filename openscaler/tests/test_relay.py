"""Integration test: relay server + stub PC agent + Android client + HTTP API.

Runs everything in-process on localhost.  Run:  python tests/test_relay.py
"""

import asyncio
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from shared import protocol  # noqa: E402

import websockets  # noqa: E402

# bring in Relay/Hub without running main()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "relay"))
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "relay_server", os.path.join(os.path.dirname(__file__), "..", "relay", "server.py"))
relay_server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay_server)

WS_PORT, HTTP_PORT, TOKEN = 18765, 18080, "test-token-123"


class StubController:
    """Stands in for pc/main.App — proves the agent dispatch works."""

    def status(self):
        return {"stub": True, "filter": "lanczos", "out_fps": 60.0}

    def set_filter(self, name):
        return {"filter": name}

    def toggle_framegen(self):
        return {"framegen": "interp2x"}

    def list_windows(self):
        return [{"hwnd": 1, "title": "Stub Game", "exe": "stub.exe", "visible": True}]

    def preview_jpeg(self):
        return {"mime": "image/jpeg", "w": 2, "h": 2, "b64": "AAAA"}

    def quit(self):
        return None


async def scenario():
    hub = relay_server.Hub(TOKEN)
    relay = relay_server.Relay(hub, HTTP_PORT)
    server_task = asyncio.create_task(relay.run("127.0.0.1", WS_PORT))
    await asyncio.sleep(0.3)

    # --- PC agent (real Agent class, stub controller) ---------------------
    from pc.agent import Agent
    agent = Agent(StubController(), listen_host=None,
                  relay_url=f"ws://127.0.0.1:{WS_PORT}", channel="home", token=TOKEN)
    agent.start()
    await asyncio.sleep(0.5)

    # --- Android client (real Client class) -------------------------------
    from android.client import Client
    c = Client(f"ws://127.0.0.1:{WS_PORT}", channel="home", token=TOKEN, timeout=10)

    # 1. status over the relay
    rsp = await c.send_cmd("status")
    assert rsp["payload"]["ok"] is True, rsp
    assert rsp["payload"]["result"]["stub"] is True
    print("  relay: android -> pc status OK")

    # 2. whitelisted set command with args
    rsp = await c.send_cmd("set.filter", {"filter": "nearest"})
    assert rsp["payload"]["ok"] and rsp["payload"]["result"] == {"filter": "nearest"}
    print("  relay: set.filter dispatch OK")

    # 3. unknown command rejected cleanly
    rsp = await c.send_cmd("format_c_drive")
    assert rsp["payload"]["ok"] is False and "unknown command" in rsp["payload"]["error"]
    print("  relay: command whitelist OK")

    # 4. preview passthrough
    rsp = await c.send_cmd("preview")
    assert rsp["payload"]["result"]["b64"] == "AAAA"
    print("  relay: preview OK")

    # 5. wrong token rejected
    bad = Client(f"ws://127.0.0.1:{WS_PORT}", channel="home", token="WRONG", timeout=5)
    try:
        await bad.send_cmd("status")
        assert False, "bad token should fail"
    except Exception:
        print("  relay: bad token rejected OK")

    # 6. HTTP API (MacroDroid path) — urllib is blocking, so run it in a thread
    def http_cmd():
        body = json.dumps({"channel": "home", "token": TOKEN,
                           "cmd": "toggle.framegen", "args": {}}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{HTTP_PORT}/api/cmd",
                                     data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read())

    data = await asyncio.to_thread(http_cmd)
    assert data["ok"] and data["delivered"] == 1, data
    await asyncio.sleep(0.3)  # let the cmd flow to the agent
    print("  relay: HTTP /api/cmd OK")

    # 7. HTTP status endpoint
    def http_status():
        with urllib.request.urlopen(
                f"http://127.0.0.1:{HTTP_PORT}/api/status?channel=home&token={TOKEN}",
                timeout=5) as resp:
            return json.loads(resp.read())

    data = await asyncio.to_thread(http_status)
    assert data["ok"]
    print("  relay: HTTP /api/status OK")

    # 8. health
    def http_health():
        with urllib.request.urlopen(f"http://127.0.0.1:{HTTP_PORT}/health", timeout=5) as resp:
            return json.loads(resp.read())

    assert (await asyncio.to_thread(http_health))["ok"]
    print("  relay: /health OK")

    agent.stop()
    server_task.cancel()
    try:
        await server_task
    except asyncio.CancelledError:
        pass
    print("ALL PASS")


if __name__ == "__main__":
    print("[relay integration tests]")
    asyncio.run(scenario())
