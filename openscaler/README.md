# OpenScaler — a $0, Python-powered Lossless Scaling–style stack

An open-source, **Lossless Scaling–inspired** toolkit: upscale / letterbox /
integer-scale any **windowed** game to fullscreen with high-quality filters,
add lightweight **frame generation**, watch live FPS stats — and control it all
from your **Android phone**, on the couch or across the internet via a tiny
**self-hosted relay**.

> Independent project, not affiliated with Lossless Scaling (Day One). Feature
> set inspired by it; implementation is 100% Python + built-in Windows APIs.

---

## 💰 The three tracks — what costs what

| | Track 1 · Windows PC | Track 2 · Android | Track 3 · Self-hosted relay |
|---|---|---|---|
| **Role** | The app itself: capture → framegen → scale → overlay | Remote control & phone automation | Pairs PC + phone over the internet |
| **Cost** | **$0** | **$0** | **$4–6/mo** VPS (or **$0**: Oracle always-free tier / run it on the PC) |
| **Stack** | Python + built-in Batch/PowerShell helpers (no extra software) | **Shizuku** + **Termux** (FOSS via GitHub/F-Droid), or **MacroDroid** free tier instead of paid Tasker | One Python file (`websockets`) on any $4 VPS |
| **Needed?** | ✅ always | optional | optional — only when not on the same Wi-Fi |

**Strictly-$0 setup = Track 1 + Track 2** (LAN control). Track 3 only exists to
bridge different networks.

---

## 🏗 Architecture

```
┌────────────────────────────── Track 1: Windows PC ($0) ─────────────────────────────┐
│  game window ─▶ capture (PrintWindow/BitBlt, ctypes)                                │
│             ─▶ framegen (off / dup2x / blend2x / interp2x optical flow)             │
│             ─▶ scaler (nearest / bilinear / bicubic / lanczos + CAS-style sharpen)  │
│             ─▶ overlay (borderless-topmost GDI window, input forwarding)            │
│   hotkeys ──▶ controller ◀── agent (ws server :8765) ── profiles/*.json             │
└──────────────────────────────────────────┬──────────────────────────────────────────┘
                     LAN: ws://PC-IP:8765  │  Internet: wss://relay:8765
┌──────────────────────────────────────────┴──────────────────────────────────────────┐
│ Track 3: relay ($4–6/mo)  —  websockets broker + HTTP API (MacroDroid-compatible)    │
└──────────────────────────────────────────┬──────────────────────────────────────────┘
                                           │
┌──────────────────────────────────────────┴──────────────────────────────────────────┐
│ Track 2: Android ($0)  —  Termux python client · Shizuku/rish phone control          │
│                           MacroDroid recipes (shake → toggle framegen …)             │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

## ✨ Features

**Scaling (the Lossless Scaling core)**
- `aspect` letterbox, `integer` pixel-perfect, `stretch`, `center` (1:1) modes
- Filters: `nearest` (pixel art), `bilinear`, `bicubic`, `lanczos` + sharpen pass
- Borderless-fullscreen overlay over any windowed game, always-on-top
- Input forwarding to the game window with automatic coordinate mapping
- Per-game JSON profiles, auto-matched by exe/title

**Frame generation (lite — see honest notes below)**
- `dup2x` — frame duplication, zero cost
- `blend2x` — cheap crossfaded midpoint
- `interp2x` — real optical-flow midpoint interpolation (OpenCV DIS)

**Remote control**
- Whitelisted JSON command protocol over WebSockets (LAN or relay)
- Live stats, settings, window switching, JPEG previews from the phone
- HTTP API for MacroDroid's free-tier automation (no WebSocket needed)
- Shizuku `rish` helpers: launch games, brightness, immersive mode, fps-boost

### What this is NOT
- **Not AI frame generation.** LSFG is a trained model on GPU; `interp2x` is
  classical optical flow on CPU. It's real interpolation, but not magic.
- **Not a driver-level scaler.** We capture & re-render (like LS's scaling
  modes). Games using Raw Input may not receive forwarded mouse motion.
- Performance depends on your CPU: 720p→1080p lanczos+sharpen runs ≈30 ms/frame
  on a slow sandbox core (≈10 ms on a typical desktop); `bilinear` is faster.

---

## 🚀 Quick start

### Track 1 — Windows PC ($0)

```powershell
# 1) install (PowerShell — built-in) : Python + free pip deps
powershell -ExecutionPolicy Bypass -File pc\wrappers\install.ps1

# 2) see what you can attach to
pc\wrappers\run.bat --list-windows

# 3) scale a game (Batch launcher)
pc\wrappers\run.bat --attach game.exe --mode aspect --filter lanczos --framegen interp2x

# or drive it from PowerShell with a profile
powershell -File pc\wrappers\scale-game.ps1 -Exe game.exe -Framegen interp2x -Filter lanczos
```

**Hotkeys:** `Ctrl+Alt+S` passthrough · `F` cycle framegen · `L` cycle filter ·
`M` cycle mode · `P` toggle stats.

### Track 2 — Android ($0)

```bash
# inside Termux (F-Droid build)
bash android/setup_termux.sh
python android/client.py --direct ws://PC-IP:8765 status
python android/client.py --direct ws://PC-IP:8765 toggle framegen
python android/client.py --direct ws://PC-IP:8765 preview shot.jpg
python android/client.py --direct ws://PC-IP:8765 watch        # live stats
```

Phone-side extras via **Shizuku** (no root): `bash android/rish_helper.sh start-game com.game/.MainActivity`.
Visual automation via **MacroDroid** free tier: see [`android/MACRODROID.md`](android/MACRODROID.md).

### Track 3 — Self-hosted relay (~$4–6/mo)

```bash
# on any Ubuntu/Debian VPS (Hetzner CX22, DO, Vultr, Oracle free tier...)
scp -r relay/ root@YOUR-VPS:/tmp/ && ssh root@YOUR-VPS 'bash /tmp/relay/deploy.sh'
# -> prints your token; wire it into both ends:
```

```powershell
pc\wrappers\run.bat --attach game.exe --relay wss://YOUR-VPS:8765 --channel home --token TOKEN
```
```bash
python android/client.py --relay wss://YOUR-VPS:8765 --channel home --token TOKEN status
```

Docker + TLS (Caddy) instructions: [`relay/README.md`](relay/README.md).

---

## 🎮 Command reference (from phone / curl)

| Command | Effect |
|---|---|
| `status` | full stats + settings |
| `set filter lanczos` | `nearest\|bilinear\|bicubic\|lanczos` |
| `set framegen interp2x` | `off\|dup2x\|blend2x\|interp2x` |
| `set mode integer` | `stretch\|aspect\|integer\|center` |
| `set fps 120` | output cap |
| `toggle framegen` / `toggle stats` | cycle / overlay |
| `attach game.exe` | switch target window |
| `profile NAME` | apply saved profile |
| `preview out.jpg` | JPEG snapshot |
| `windows` / `quit` | list windows / close app |

The PC agent **only executes this whitelist** — arbitrary shell from the phone
is deliberately impossible. MacroDroid/curl can use the same via
`POST http://relay:8080/api/cmd`.

## ⚙️ Config

`pc/config.json` — target, output size, filter, framegen, fps caps, agent
(LAN host/port, relay URL/channel/token), overlay flags. CLI flags override
the file. Per-game profiles live in `pc/profiles/*.json` (see
`example-game.json`).

## 🗂 Layout

```
openscaler/
├── shared/protocol.py      # JSON message protocol (all three tracks)
├── pc/                     # Track 1 — Windows app
│   ├── main.py             #   entry + controller
│   ├── win32.py capture.py overlay.py hotkeys.py   # ctypes/GDI layer
│   ├── scaler.py framegen.py agent.py profiles.py  # pipeline & control
│   ├── config.json  requirements.txt  profiles/
│   └── wrappers/           #   run.bat install.ps1 scale-game.ps1 diag.ps1
├── android/                # Track 2 — Termux/Shizuku/MacroDroid
│   ├── client.py setup_termux.sh rish_helper.sh MACRODROID.md
├── relay/                  # Track 3 — broker + HTTP API
│   ├── server.py deploy.sh Dockerfile systemd/
└── tests/                  # scaler/framegen unit tests + relay e2e
```

## 🧪 Tests

```bash
python tests/test_scaler_framegen.py   # geometry, filters, all 4 framegen engines, perf
python tests/test_relay.py             # relay + agent + android client + HTTP API e2e
```

Both suites pass in CI-style runs; the Windows capture/overlay layer needs a
real Windows box (clear errors are raised elsewhere).

## 🔒 Security notes

- Shared token auth (constant-time compare) on every connection; whitelist
  command dispatch; 1 MiB message cap.
- `ws://` is plaintext — fine for LAN/testing. Use **wss://** behind Caddy on
  a real VPS (auto-TLS, 6-line config in `relay/README.md`).
- Bind the LAN agent to `127.0.0.1` unless you trust your network.

## 📄 License

MIT — see [LICENSE](LICENSE).
