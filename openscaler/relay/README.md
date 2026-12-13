# Track 3 — Self-hosted relay · ~$4–6/month (or $0 on free tiers)

The relay pairs the PC agent with Android controllers **over the internet** —
needed when you're not on the same Wi-Fi. It is a single ~300-line Python file
with one dependency (`websockets`).

## Cost options

| Option | Cost | Notes |
|--------|------|-------|
| Cheap VPS (Hetzner CX22, DO droplet, Vultr, Oracle Free Tier) | $4–6/mo | Oracle Cloud *always-free* = **$0** (credit card for signup) |
| Run the relay on the PC itself | $0 | only helps LAN / port-forwarded setups |
| GitHub Codespace / free container host | $0 | sleep/wake caveats |

## Deploy on a VPS (30 seconds)

```bash
scp -r relay/ root@YOUR-VPS:/tmp/ && ssh root@YOUR-VPS 'bash /tmp/relay/deploy.sh'
```

The script installs Python + websockets under `/opt/openscaler-relay`, generates
a random token, and starts a hardened systemd service (`openscaler-relay.service`).

## Run with Docker instead

```bash
docker build -t openscaler-relay relay/
docker run -d --name openscaler-relay -p 8765:8765 -p 8080:8080 \
  -e OPENSCALER_TOKEN=YOUR-TOKEN openscaler-relay
```

## TLS (recommended)

Plain `ws://` encrypts nothing. For real traffic put **Caddy** in front — 6 lines
of config, automatic Let's Encrypt:

```
relay.example.com {
    reverse_proxy 127.0.0.1:8080
    @ws header Connection *Upgrade*
    handle / {
        reverse_proxy 127.0.0.1:8765
    }
}
```

Then clients use `wss://relay.example.com:8765`. The relay itself can also do
TLS directly: `python server.py --tls-cert cert.pem --tls-key key.pem`.

## HTTP API (for MacroDroid & curl)

```
POST /api/cmd      {"channel":"home","token":"...","cmd":"set.filter","args":{"filter":"lanczos"}}
GET  /api/status?channel=home&token=...
GET  /health
```

`POST /api/cmd` injects a command to the PC agent exactly like a WebSocket
client would — this is how MacroDroid's free-tier HTTP action drives OpenScaler.

## Endpoints & message flow

```
Android client ──ws/wss──▶ relay ──ws──▶ PC agent
MacroDroid ────http POST──▶ relay ──ws──▶ PC agent
```

- Auth: shared token in the `hello` message (constant-time compare).
- Channels: any string; both sides must use the same (`home` by convention).
- Relay caches the PC's last `status` event for `GET /api/status`.
- Max message 1 MiB; heartbeats every 30 s; auto-reconnect on both ends.
