# MacroDroid recipes (visual alternative to Tasker — free tier)

Tasker is paid; **MacroDroid's free tier** (5 macros, from Play Store or F-Droid)
can drive OpenScaler with zero code, through the relay's **HTTP API** so no
WebSocket support is needed.

> Tip: MacroDroid's HTTP Request action works against either the Track 3 relay
> (`http://relay-host:8080/api/cmd`) or the PC agent's LAN port via any tiny
> HTTP bridge — the relay is the easy path.

## Recipe 1 — Shake phone → toggle frame generation

| Step | Setting |
|------|---------|
| **Trigger** | Shake Device |
| **Action** | HTTP Request → `POST http://YOUR-RELAY:8080/api/cmd` |
| **Body** (JSON) | `{"channel":"home","token":"YOUR-TOKEN","cmd":"toggle.framegen","args":{}}` |
| **Action** | Notification → "OpenScaler: framegen toggled" |

## Recipe 2 — Home-screen tiles for one-tap profiles

Create a **Quick Settings tile** or **Home screen shortcut** macro:

- Trigger: Home Screen Shortcut
- Action: HTTP Request → `POST http://YOUR-RELAY:8080/api/cmd`
- Body: `{"channel":"home","token":"YOUR-TOKEN","cmd":"profile.apply","args":{"name":"elden-ring"}}`

Repeat per game (each is one macro slot — free tier has 5).

## Recipe 3 — Plug in charger → max performance profile

| Step | Setting |
|------|---------|
| **Trigger** | Power Connected |
| **Action** | HTTP Request → `POST http://YOUR-RELAY:8080/api/cmd` |
| **Body** | `{"channel":"home","token":"YOUR-TOKEN","cmd":"set.framegen","args":{"framegen":"interp2x"}}` |
| **Action** | HTTP Request → `.../api/cmd` with `{"cmd":"set.fps","args":{"fps":120}}` |

## Recipe 4 — Read PC status on screen

- Trigger: Shake Device (up/down)
- Action: HTTP Request → `GET http://YOUR-RELAY:8080/api/status?channel=home&token=YOUR-TOKEN`
- Action: Notification/Toast → display response

## Notes

- The relay caches the PC's last `status` event, so `/api/status` answers even
  while the phone and PC can't talk in real time.
- Replace `YOUR-RELAY` with your VPS hostname and `YOUR-TOKEN` with the token
  generated in Track 3.
- No relay? On the same Wi-Fi you can point MacroDroid at a tiny LAN HTTP
  bridge; simplest is still to run the relay on your PC and use
  `http://PC-IP:8080/api/cmd` — the PC's relay is then $0 too.
