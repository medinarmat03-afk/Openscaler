# Track 2 — Android remote (Termux + Shizuku) · $0

Control the OpenScaler PC app from your phone. Everything here is **free and
open source** (F-Droid / GitHub):

| Piece | What it is | Where to get it |
|-------|-----------|-----------------|
| **Termux** | Terminal + Python for Android | F-Droid (recommended) or GitHub |
| **Shizuku** | Privileged APIs without root (`rish` shell) | F-Droid or github.com/RikkaApps/Shizuku |
| **MacroDroid** *(optional)* | Visual automation instead of paid Tasker | Play Store (free tier = 5 macros) |

## Setup (Termux)

```bash
pkg install git          # if you'll clone the repo; or just copy the android/ folder over
bash setup_termux.sh     # python + deps
```

Put your connection info in `~/.openscaler/config.json` (copied from
`client_config.json`):

```json
{ "direct_url": "ws://192.168.1.10:8765", "channel": "home", "token": "" }
```

## Everyday commands

```bash
# LAN (same Wi-Fi as the PC):
python client.py --direct ws://PC-IP:8765 status
python client.py --direct ws://PC-IP:8765 watch          # live stats stream
python client.py --direct ws://PC-IP:8765 set filter lanczos
python client.py --direct ws://PC-IP:8765 toggle framegen
python client.py --direct ws://PC-IP:8765 attach game.exe
python client.py --direct ws://PC-IP:8765 preview shot.jpg

# Over the internet (Track 3 relay):
python client.py --relay wss://relay.example.com:8765 --channel home --token SECRET status
```

## Shizuku extras (phone-side control, no root)

1. Install & start **Shizuku** (wireless debugging: `adb pair` once, or via PC adb).
2. Shizuku app → *Download rish* → copy it to `~/bin/rish` in Termux.
3. Use the helper:

```bash
bash rish_helper.sh start-game com.game/.MainActivity
bash rish_helper.sh brightness 200
bash rish_helper.sh immersive        # hide status/nav bars while gaming
bash rish_helper.sh fps-boost        # kill background apps, force GPU render
```

## True stretch (phone display)

Force a display resolution with a different aspect than the panel — games that
render to it get **stretched to fill the whole screen** (the classic "stretch
res" trick), no root needed thanks to Shizuku's shell-level `wm` access:

```bash
python client.py stretch 2400x1080     # or: bash rish_helper.sh stretch 2400x1080
python client.py stretch-reset         # back to native panel resolution
python client.py density 420           # optional: adjust UI density alongside
python client.py density-reset
```

Tip: pick a resolution with a *wider or narrower* aspect than your panel
(e.g. 16:9 `2400x1080` on a 20:9 phone) — that mismatch is what produces the
stretch. Reset afterwards if anything looks off; a reboot also clears it.

## MacroDroid instead of code

See [MACRODROID.md](MACRODROID.md) — shake your phone to toggle frame
generation, one-tap game profiles, etc., all through the relay's HTTP API.
