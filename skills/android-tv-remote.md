---
name: android-tv-remote
description: "Control Android TV boxes via ADB over Tailscale — send key events, take screenshots, launch apps, manage paired TVs."
version: 1.0.0
author: Omer Nesher
license: MIT
metadata:
  hermes:
    tags: [android, tv, adb, tailscale, remote-control, automation]
    related_skills: []
---

# Android TV Remote Control

Control Android TV boxes via ADB over Tailscale/LAN. See the screen, send commands, launch apps.

## Registered TVs

| ID | Name | Location | Tailscale Hostname | ADB Port | Status |
|----|------|----------|-------------------|----------|--------|
| tv-1 | parents-living-room | Parents living room | `100.110.31.103` | 5555 | ✅ Paired |
| tv-2 | omer-living-room | Omer's home living room | `hometv` (Tailscale magic DNS: `100.126.19.19`) | 5555 | ✅ Paired |

To register a new TV, use `fact_store add category=tv` with hostname, location, and name.

## Quick Reference

### Connect to a TV

```bash
adb connect <TV_TAILSCALE_IP>:5555
```

If connection fails: `adb disconnect <IP>:5555` then reconnect.

### Send Key Events

```bash
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_XXX
```

**Navigation:**
| Keycode | Action |
|---------|--------|
| `KEYCODE_HOME` | Home screen |
| `KEYCODE_BACK` | Back |
| `KEYCODE_DPAD_UP` | Up |
| `KEYCODE_DPAD_DOWN` | Down |
| `KEYCODE_DPAD_LEFT` | Left |
| `KEYCODE_DPAD_RIGHT` | Right |
| `KEYCODE_DPAD_CENTER` | Select/OK/Enter |
| `KEYCODE_MENU` | Menu |
| `KEYCODE_SEARCH` | Search |

**Media:**
| Keycode | Action |
|---------|--------|
| `KEYCODE_MEDIA_PLAY_PAUSE` | Play/Pause |
| `KEYCODE_MEDIA_STOP` | Stop |
| `KEYCODE_MEDIA_NEXT` | Next track |
| `KEYCODE_MEDIA_PREVIOUS` | Previous track |
| `KEYCODE_MEDIA_REWIND` | Rewind |
| `KEYCODE_MEDIA_FAST_FORWARD` | Fast forward |

**Volume:**
| Keycode | Action |
|---------|--------|
| `KEYCODE_VOLUME_UP` | Volume up |
| `KEYCODE_VOLUME_DOWN` | Volume down |
| `KEYCODE_MUTE` | Mute |

**TV-specific:**
| Keycode | Action |
|---------|--------|
| `KEYCODE_POWER` | Power |
| `KEYCODE_SLEEP` | Sleep |
| `KEYCODE_WAKEUP` | Wake |
| `KEYCODE_CHANNEL_UP` | Channel up |
| `KEYCODE_CHANNEL_DOWN` | Channel down |
| `KEYCODE_INFO` | Info |
| `KEYCODE_EPG` | TV Guide |
| `KEYCODE_CAPTIONS` | Closed captions |
| `KEYCODE_SETTINGS` | Settings |

### Take a Screenshot (See the Screen)

```bash
# Capture and pull in one step
adb -s <TV_IP>:5555 exec-out screencap -p > /tmp/tv_screen.png
```

Then either:
1. **Send to Omer:** Include `MEDIA:/tmp/tv_screen.png` in a Telegram message
2. **Analyze with vision:** Use `mcp_claude_code_claude_code` to look at `/tmp/tv_screen.png` and describe what's on screen

### Launch Apps by Package Name

```bash
adb -s <TV_IP>:5555 shell monkey -p <package.name> 1
```

**Known app packages (discovered via pm list packages):**
| App | Package | Launch Activity |
|-----|---------|----------------|
| yes+ | `il.co.yes.yesplus` | `com.onoapps.yestv.ui.activities.splash.SplashActivity` |
| YouTube | `com.google.android.youtube.tv` | (use `am start -p`) |
| Netflix | `com.netflix.ninja` | (use `am start -p`) |
| Stremio | `com.stremio.one` | (use `am start -p`) |
| Spotify | `com.spotify.tv.android` or `com.spotify.tv` | (use `am start -p` or `monkey`) |
| Disney+ | `com.disney.disneyplus` | (use `am start -p`) |

Launch an app:
```bash
# If you know the full activity:
adb -s <TV_IP>:5555 shell am start -n "package.name/activity.name"

# Or just let Android pick the default launcher activity:
adb -s <TV_IP>:5555 shell monkey -p package.name 1
# (Note: monkey sometimes fails on Android TV. Use am start -n as fallback.)

# To discover the launch activity of an app:
adb -s <TV_IP>:5555 shell dumpsys package <package.name> | grep -A3 'MAIN\|LAUNCHER'
```

Discover all packages:
```bash
adb -s <TV_IP>:5555 shell pm list packages | sort
adb -s <TV_IP>:5555 shell pm list packages | grep -E 'youtube|netflix|spotify|disney|prime|hbo|yes'
```

### Send Text

For text input (search, URL entry), use ADBKeyBoard if installed:
```bash
adb -s <TV_IP>:5555 shell am broadcast -a ADB_INPUT_TEXT --es msg "text to type"
```

Or use the generic method (limited ASCII only):
```bash
adb -s <TV_IP>:5555 shell input text "text"
```

### Get TV Info

```bash
adb -s <TV_IP>:5555 shell getprop ro.product.model
adb -s <TV_IP>:5555 shell getprop ro.product.manufacturer
adb -s <TV_IP>:5555 shell getprop ro.build.version.release
```

## First-Time Setup (for new TV)

1. Install Tailscale on the TV box (Google Play Store or sideload APK)
2. Enable Developer Options: Settings → Device Preferences → About → tap "Build" 7 times
3. Enable USB Debugging: Settings → Developer Options → USB Debugging
4. Enable Network Debugging (if available): same menu
5. Connect via ADB from hpg6:
   ```bash
   adb connect <TV_TAILSCALE_IP>:5555
   ```
6. Accept the RSA key prompt on the TV screen ("Allow USB debugging?" → Always allow)
7. Save the TV to fact_store with IP, location, and name
8. Test: `adb shell input keyevent KEYCODE_HOME`

## Architecture

```
AI Agent (terminal tool) → adb shell input keyevent → Android TV (Tailscale)
```

Why direct ADB:
- No extra libraries needed (ADB installed on hpg6)
- No Docker, no REST wrappers
- Pair once, use forever
- Screencap gives us visual feedback
- Tailscale gives stable IP across reboots

## EPG Integration (Electronic Program Guide)
## EPG Setup (Electronic Program Guide)

The EPG tells you **what's playing now and next** on every channel. The source is `https://iptv-epg.org/` — a free, public Israeli TV guide covering all providers (yes, HOT, public channels).

### Step 1: Download the EPG file

```bash
mkdir -p ~/.hermes/data/epg
curl -sL 'https://iptv-epg.org/files/epg-il.xml' -o ~/.hermes/data/epg/epg-il.xml
```

This downloads an XMLTV file (~7.5MB) with 159 channels and 19K+ programmes.

### Step 2: Set up daily auto-refresh (cron)

Schedule a daily cron job at 5:00 AM to keep the EPG fresh:

```bash
# In Hermes: cronjob action=create prompt="Download fresh EPG from https://iptv-epg.org/files/epg-il.xml to ~/.hermes/data/epg/epg-il.xml" schedule="0 5 * * *" name="epg-daily-update"
```

Or add it manually to crontab:
```bash
crontab -e
# Add: 0 5 * * * curl -sL 'https://iptv-epg.org/files/epg-il.xml' -o ~/.hermes/data/epg/epg-il.xml
```

### Step 3: Query the EPG — "What's playing now?"

```python
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
import os

# Load EPG
epg_path = os.path.expanduser('~/.hermes/data/epg/epg-il.xml')
tree = ET.parse(epg_path)
root = tree.getroot()

# Get current time in XMLTV format
now = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')

# Find channel ID by display name
def find_channel_id(name):
    for ch in root.findall('.//channel'):
        dn = ch.find('display-name')
        if dn is not None and name in dn.text:
            return ch.get('id')
    return None

# What's on now for a channel
def whats_on(channel_id):
    for prog in root.findall(f'.//programme[@channel="{channel_id}"]'):
        start = prog.get('start')[:12]
        stop = prog.get('stop')[:12]
        if start <= now < stop:
            title = prog.find('title')
            desc = prog.find('desc')
            result = f"Now: {title.text if title is not None else 'Unknown'}"
            if desc is not None:
                result += f"\n     {desc.text[:200]}"
            return result
    return "Nothing found (off-air or unknown channel)"

# Example: check channel 11 (כאן 11)
ch_id = find_channel_id('כאן 11')
if ch_id:
    print(f"כאן 11: {whats_on(ch_id)}")
```

### Step 4: Map channel numbers to EPG channel IDs

The `yes_channels.json` file has channel numbers (e.g., 73 → "ערוץ האוכל"). The EPG has channel IDs (e.g., `ערוץהאוכל.il`). To bridge them:

```python
import json

# Load number-to-name mapping
with open(os.path.expanduser('~/.hermes/data/yes_channels.json')) as f:
    number_to_name = json.load(f)

# Channel 73 → "ערוץ האוכל" → find EPG ID
ch_name = number_to_name.get('73')           # "ערוץ האוכל"
ch_id = find_channel_id(ch_name)             # "ערוץהאוכל.il"
print(f"Channel 73: {whats_on(ch_id)}")     # What's on now
```

### Channel ID Mapping (YES channels)

| Channel ID | Display Name |
|-----------|-------------|
| `yesMOVIESDRAMA.il` | yes MOVIES DRAMA |
| `yesMOVIESACTION.il` | yes MOVIES ACTION |
| `yesMOVIESCOMEDY.il` | yes MOVIES COMEDY |
| `yesקולנועישראלי.il` | yes קולנוע ישראלי |
| `yesTVDRAMA.il` | yes TV DRAMA |
| `yesTVACTION.il` | yes TV ACTION |
| `yesTVCOMEDY.il` | yes TV COMEDY |
| `yesדוקו.il` | yes דוקו |
| `YesPOPUP.il` | Yes POP UP |
| `yesMOVIESKIDS.il` | yes MOVIES KIDS |
| `yesBollywood.il` | yesBollywood |
| `כאן11.il` | כאן 11 |
| `קשת.il` | קשת (Channel 12) |
| `רשת.il` | רשת (Channel 13) |
| `ערוץ14.il` | ערוץ 14 |

For a full channel list:
```bash
python3 -c "
import xml.etree.ElementTree as ET
root = ET.parse(os.path.expanduser('~/.hermes/data/epg/epg-il.xml')).getroot()
for ch in root.findall('.//channel'):
    name = ch.find('display-name')
    print(f'{ch.get(\"id\"):40s} {name.text if name is not None else \"\"}')
"
```

### Channel Number → Name Mapping (yes+)

Full mapping from the yes price list (mehiron_murhav.pdf), sourced from yes.co.il. This maps the numeric channel number (e.g. 73) to the channel name shown in the yes+ app.

The full JSON is at `~/.hermes/data/yes_channels.json` (147 channels).

**Entertainment:**
| # | Name |
|---|------|
| 4 | yes ישראלי |
| 8 | yes דוקו |
| 9 | ערוץ 9 |
| 11 | כאן 11 |
| 12 | קשת 12 |
| 13 | רשת 13 |
| 14 | ערוץ 14 |
| 15 | i24NEWS (עברית) |
| 18 | yes TV DRAMA |
| 19 | yes TV ACTION |
| 20 | yes TV COMEDY |
| 23 | רק ישראלי-23 |
| 24 | מוזיקה 24 |
| 30 | HALA TV |
| 31 | !E |
| 33 | מכאן 33 |
| 35 | ויוה טלנובלות |
| 41 | נשיונל ג'אוגרפיק |
| 42 | דיסקברי |
| 43 | NG WILD |
| 44 | ערוץ ההיסטוריה |
| 47 | Animal Planet |
| 50 | ONE |
| 55 | 5SPORT HD |
| 56 | 5PLUS HD |
| 61 | EUROSPORT |
| 62 | EUROSPORT 2 |
| 73 | ערוץ האוכל |
| 74 | החיים הטובים |
| 80 | כאן חינוכית |
| 82 | הופ! |
| 87 | ערוץ הילדים |
| 89 | דיסני |
| 90 | ZOOM |
| 91 | ניקלודיאון |
| 97 | הידברות |
| 98 | ערוץ 98 |
| 99 | ערוץ הכנסת |
| 102 | CNN |
| 103 | SKY NEWS |
| 104 | FRANCE 24 |
| 105 | FOX NEWS |
| 106 | בלומברג |
| 126 | METV |
| 133 | ARTE |
| 148 | JIM JAM (אנגלית) |
| 204 | MTV |
| 205 | TLC |
| 221 | ערוץ דוק |
| 223 | JIM JAM (רוסית) |

**Movies:**
| # | Name |
|---|------|
| 1 | yes Movies DRAMA |
| 2 | yes Movies ACTION |
| 3 | yes Movies COMEDY |
| 5 | yes+CINEMA |
| 6 | yes+DIAMONDS |
| 77 | yes MOVIES KIDS |

**Kids:**
| # | Name |
|---|------|
| 81 | בייבי |
| 83 | ילדות ישראלית |
| 84 | דיסני ג'וניור |
| 85 | ניק ג'וניור |
| 86 | ערוץ הכוכבים |
| 88 | ZOOM TOON |
| 92 | WIZ |
| 93 | ג'וניור |
| 94 | Teennick |
| 95 | ערוץ לולי |
| 96 | ערוץ ילדותי |

**Sports:**
| # | Name |
|---|------|
| 49 | one2 |
| 51 | ספורט 1 HD |
| 52 | ספורט 2 HD |
| 53 | ספורט 3 HD |
| 54 | ספורט 4 HD |
| 57 | 5GOLD |
| 58 | 5LIVE HD |
| 59 | 5STARS HD |
| 60 | 5MAX |
| 64 | ספורט 6 |
| 70 | EDGE |
| 71 | DOCO ONE |
| 560 | 5SPORT 4K |

**Radio:**
| # | Name |
|---|------|
| 732 | כאן 88 |
| 736 | כאן ב' |
| 739 | גלגל"צ |
| 741 | כאן קול המוזיקה |
| 742 | כאן ג' |
| 748 | כאן רקע |

**Full JSON:** `~/.hermes/data/yes_channels.json` — includes all 147 channels (Russian, Arabic, German, premium, etc.)

### Switching to a Channel by Name

```python
import json
import json, os
with open(os.path.expanduser('~/.hermes/data/yes_channels.json')) as f:
    data = json.load(f)

# Find channel number by name
name = "ערוץ האוכל"
for ch in data['channels']:
    if name in ch['name']:
        channel_num = ch['num']
        break

# Switch to channel on TV
# adb -s <TV_IP>:5555 shell input keyevent KEYCODE_DPAD_CENTER  # open yes+
# Then type digits or navigate
```

For yes+ specifically, to tune to a channel, send individual digit keycodes:
```bash
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_DPAD_CENTER
sleep 1
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_7 KEYCODE_3
```

### Now playing on given channel
Query EPG by channel ID with current UTC timestamp (`datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')`).

## yes+ App Remote Control (via ADB)

The yes+ app (`il.co.yes.yesplus`) can be controlled programmatically via ADB.

### Launch yes+
```bash
adb -s <TV_IP>:5555 shell am start -n "il.co.yes.yesplus/com.onoapps.yestv.ui.activities.splash.SplashActivity"
```

Note: yes+ opens directly to the last tuned live channel (player view). Press BACK once to reach the main navigation.

### Navigate the Main Menu

yes+ has 9 main navigation tabs (RTL order):
**yes+** → **ערוצים** → **CatchUp** → **ישראלי+** → **סדרות** → **סרטים** → **דוקו** → **מוזיקה** → **ילדים ונוער**

To switch tabs, navigate up from content to the tab bar, then press LEFT/RIGHT:
```bash
# Go up to nav bar
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_DPAD_UP

# Navigate between tabs
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_DPAD_LEFT   # previous tab (in RTL)
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_DPAD_RIGHT  # next tab (in RTL)
```

### Switch to a Channel

From anywhere in the app, simply type the channel number digits:
```bash
# Channel 73 (ערוץ האוכל)
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_7 KEYCODE_3
```

### Access the EPG/TV Guide
From any live channel view, navigate up to reveal the EPG guide with day tabs and program listings.

### Search
Navigate to the search icon (top-right) or use the CatchUp tab which has a Hebrew keyboard interface.

### Important Notes
- **DRM protection**: yes+ live video player blocks screenshots (returns black frames). The UI above the player is usually also blocked.
- **DRM-free areas**: The main nav tabs (channels grid, series/movie browse, catch-up) CAN be screenshotted.
- The app uses ExoPlayer (ExoPlayer library, `exo_content_frame` ID).
- Screenshots of the Android TV home screen work fine (yes+ app appears in the app grid).

## TvOverlay — Notification Overlays on TV

[TvOverlay](https://github.com/tabdeveloper/TvOverlay) is an Android app that runs an HTTP API server on port 5001 and can display overlay notifications on the TV screen.

### Package Info
- **Package:** `com.tabdeveloper.tvoverlay`
- **Port:** 5001 (HTTP API server)
- **Works on:** Both registered TVs (parents' and home) — verify port is listening before sending

### Status Check

Check if the TvOverlay server is running:
```bash
# Check via ADB if port 5001 is listening
adb -s <TV_IP>:5555 shell netstat -tlnp 2>/dev/null | grep 5001
# Expected: tcp6 0 0 [::]:5001 [::]:* LISTEN
```

### Send a Notification

POST to the TvOverlay HTTP API:
```bash
curl -X POST http://<TV_IP>:5001/notify \
  -H "Content-Type: application/json" \
  -d '{"title":"🦊 סמי","message":"הודעת בדיקה","duration":5000}'
```

Successful response: `{"success":true,"message":"Notification received"}` (HTTP 200)

### API Spec

- **Endpoint:** `POST http://<TV_IP>:5001/notify`
- **Payload:** JSON with fields:
  - `title` (string, required) — notification title
  - `message` (string, required) — notification body text
  - `duration` (int, optional) — display duration in ms (default: 5000)
- **Response:** `{"success":true,"message":"Notification received"}` (HTTP 200)

### Known Limitations

- **DRM blocking:** When yes+ or other DRM-protected content is playing (live TV with video player), the overlay may not appear in screenshots but DOES appear on the actual TV screen. The API returns 200 either way.
- **Server requires app launch:** TvOverlay's HTTP server starts when the app's activity is foregrounded. The port won't be listening unless the app has been opened at least once after boot. If port 5001 isn't responding, ask Omer to open the TvOverlay app manually on the TV.
- **Overlay appearance:** Notifications appear as a small pill/badge overlay, typically in the top portion of the screen. Duration defaults to 5 seconds.

### Verification Protocol

1. `adb connect <TV_IP>:5555` — connect to TV
2. `adb -s <IP>:5555 shell netstat -tlnp 2>/dev/null | grep 5001` — verify server is up
3. Send test notification via curl
4. Optionally take a screencap to verify (note: DRM may hide the overlay in screencaps)

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `Connection refused` | TV needs USB Debugging enabled in Developer Options |
| `Failed to authenticate` | Approve the RSA key prompt on the TV screen |
| `Device unauthorized` | `adb kill-server` then `adb connect` again |
| `Connection timeout` on simple commands (echo, ping) | TV went offline/sleep. Ping first to check reachability, then reconnect: `adb disconnect <IP>:5555 && adb connect <IP>:5555` |
| Screencap returns black | Some apps/DRM content block screencap (Netflix, Prime Video) |
