#!/data/data/com.termux/files/usr/bin/bash
# ============================================================
#  OpenScaler - Shizuku/rish helper (Track 2)
#  Privileged phone control WITHOUT root, using Shizuku
#  (free & open source: F-Droid or github.com/RikkaApps/Shizuku).
#
#  Prereqs:
#    1) Install + start the Shizuku app (wireless debugging or adb)
#    2) Copy Shizuku's 'rish' binary/script to ~/bin/rish
#       (Shizuku app -> "Download rish" then:  mkdir -p ~/bin)
#    3) bash rish_helper.sh <command>
# ============================================================
set -e
RISH="$HOME/bin/rish"

if [ ! -f "$RISH" ]; then
    echo "rish not found at $RISH"
    echo "Install Shizuku (F-Droid/github) and copy its rish script there."
    exit 1
fi

case "$1" in
    start-game)
        # rish_helper.sh start-game com.game/.MainActivity
        "$RISH" -c "am start -n $2" ;;
    stop-game)
        "$RISH" -c "am force-stop $2" ;;
    stretch)
        # TRUE STRETCH for the phone's own games: force a custom display
        # resolution whose aspect differs from the panel — the compositor
        # scales it to fill the screen.  e.g. 16:9 into a 20:9 phone:
        #   rish_helper.sh stretch 2400x1080
        "$RISH" -c "wm size $2" ;;
    stretch-reset)
        "$RISH" -c "wm size reset" ;;
    density)
        # pair with stretch to keep UI scale sane:  rish_helper.sh density 420
        "$RISH" -c "wm density $2" ;;
    density-reset)
        "$RISH" -c "wm density reset" ;;
    brightness)
        # rish_helper.sh brightness 128
        "$RISH" -c "settings put system screen_brightness $2" ;;
    immersive)
        # hide status/nav bars for max game area (reversible: 'restore-ui')
        "$RISH" -c "cmd overlay enable com.android.systemui.immersive.fullscreen" ;;
    restore-ui)
        "$RISH" -c "cmd overlay disable com.android.systemui.immersive.fullscreen" ;;
    fps-boost)
        # kill background apps + force GPU rendering (best-effort, stock Android)
        "$RISH" -c "settings put global force_gpu_rendering 1"
        for pkg in $($RISH -c "pm list packages -3" | sed 's/package://'); do
            case "$pkg" in com.termux*|org.shizuku*|*) ;; esac
        done
        "$RISH" -c "am kill-all" ;;
    wifi-ip)
        "$RISH" -c "ip route | grep wlan0" ;;
    status)
        "$RISH" -c "dumpsys activity activities | grep -E 'topResumedActivity|ResumedActivity' | head -3" ;;
    *)
        echo "usage: bash rish_helper.sh {start-game|stop-game|stretch|stretch-reset|density|density-reset|brightness|immersive|restore-ui|fps-boost|wifi-ip|status} [args]"
        echo "  start-game com.game/.MainActivity"
        echo "  stretch 2400x1080        (true stretch: force display resolution)"
        echo "  stretch-reset            (restore native panel resolution)"
        echo "  density 420"
        echo "  brightness 128"
        exit 1 ;;
esac
