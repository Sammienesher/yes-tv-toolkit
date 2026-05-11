---
name: yes-tv
description: "yes TV channel intelligence — channel number↔name mapping, EPG lookups, and channel switching via ADB"
version: 1.0.0
author: Omer Nesher
metadata:
  hermes:
    tags: [yes, tv, channel, epg, israeli-tv]
    related_skills: [android-tv-remote]
---

# yes TV Integration

High-level TV channel operations for yes (Israeli satellite TV). Maps channel numbers to names, queries what's on, and switches channels via ADB.

## Data Sources

- **Channel mapping:** `~/.hermes/data/yes_channels.json` — 147 channels, number→name
- **EPG data:** `~/.hermes/data/epg/epg-il.xml` — daily auto-updated
- **EPG DB:** `~/.hermes/data/epg/epg.db` — SQLite index of EPG for fast queries, rebuilt daily
- **Script:** `~/.hermes/scripts/epg_db.py` — parses XML → SQLite, query CLI
- **TV connection:** ADB over Tailscale (see `android-tv-remote` skill for setup)

## Channel Lookups

### By number → name

```python
import json, os
with open(os.path.expanduser('~/.hermes/data/yes_channels.json')) as f:
    channels = json.load(f)

name = channels.get('73')  # → "ערוץ האוכל"
```

### By name → number

```python
import json, os
with open(os.path.expanduser('~/.hermes/data/yes_channels.json')) as f:
    channels = json.load(f)

target = "ערוץ האוכל"
for num, name in channels.items():
    if target in name:
        print(num)  # → 73
```

## EPG Queries

EPG data is indexed into SQLite daily for fast queries. Use the `epg_db.py` script:

### Setup

1. Download the EPG file (auto at 05:00 daily):
   ```bash
   curl -sL 'https://iptv-epg.org/files/epg-il.xml' -o ~/.hermes/data/epg/epg-il.xml
   ```

2. Index into SQLite:
   ```bash
   python3 ~/.hermes/scripts/epg_db.py index
   ```

### What's on channel X now + upcoming

```bash
python3 ~/.hermes/scripts/epg_db.py now <channel>
# e.g. python3 ~/.hermes/scripts/epg_db.py now 13
# e.g. python3 ~/.hermes/scripts/epg_db.py now "כאן 11"
```

### What's playing between hours

```bash
python3 ~/.hermes/scripts/epg_db.py range <channel> <start_h> <end_h>
# e.g. python3 ~/.hermes/scripts/epg_db.py range 13 19 21
```

### List all indexed channels with yes numbers

```bash
python3 ~/.hermes/scripts/epg_db.py channels
```

### Daily Refresh (automatic)

The `epg-daily-update` cron job (05:00) downloads the XML **and** runs the index. No manual steps needed.

## Switching Channels

### Switch to a channel by name or number

```python
import subprocess, json, time

# === CONFIGURE THESE ===
TV_IP = "100.110.31.103"         # Your TV's Tailscale IP
CHANNELS_PATH = "~/.hermes/data/yes_channels.json"  # Channel mapping file
# =======================

import os
channels_path = os.path.expanduser(CHANNELS_PATH)
with open(channels_path) as f:
    channels = json.load(f)

def switch_to_channel(channel):
    """Switch to a channel by number (int/str) or name lookup."""
    if isinstance(channel, str) and not channel.isdigit():
        for num, name in channels.items():
            if channel in name:
                channel = num
                break
    
    digits = str(channel)
    keys = ' '.join([f'KEYCODE_{d}' for d in digits])
    
    cmd = f'adb -s {TV_IP}:5555 shell input keyevent KEYCODE_DPAD_CENTER'
    subprocess.run(cmd, shell=True)
    time.sleep(1)
    cmd = f'adb -s {TV_IP}:5555 shell input keyevent {keys}'
    subprocess.run(cmd, shell=True)
```

### ADB key event (from android-tv-remote)

```bash
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_DPAD_CENTER
sleep 1
adb -s <TV_IP>:5555 shell input keyevent KEYCODE_7 KEYCODE_3
```

## Setup for New Users

1. Generate your own `yes_channels.json` by downloading the price list PDF:
   ```bash
   curl -sL -H "Referer: https://www.yes.co.il/" \
     "https://www.yes.co.il/media/lotpfr2k/mehiron_murhav.pdf" \
     -o /tmp/yes_channels.pdf
   ```
   The PDF requires a `Referer` header — see `references/parsing-channel-pdf.md` for the full extraction technique including the referrer trick, PyMuPDF parsing approach, and validation steps.

2. Set up ADB and Tailscale on your TV (see `android-tv-remote` skill).

3. Update `TV_IP` in the switching code to your TV's Tailscale IP.

## Quick Reference: Popular Channels

| # | Name |
|---|------|
| 11 | כאן 11 |
| 12 | קשת 12 |
| 13 | רשת 13 |
| 14 | ערוץ 14 |
| 73 | ערוץ האוכל |
| 74 | החיים הטובים |
| 80 | כאן חינוכית |
| 82 | הופ! |
| 89 | דיסני |
| 90 | ZOOM |
| 99 | ערוץ הכנסת |
| 102 | CNN |

## yes+ App Structure (Mapped via ADB Exploration)

The yes+ app (Android TV, package: `il.co.yes.yesplus`, launcher: `com.onoapps.yestv.ui.activities.splash.SplashActivity`) has the following structure:

### Main Navigation Tabs (RTL)

| Tab | Purpose |
|-----|---------|
| **yes+** | Main home — hero banner + content rows (חדשים, המשך צפייה, רשימת צפייה, HBO Max) |
| **ערוצים** (Channels) | Live TV — channel cards with now-playing info, "כל הערוצים" full grid (6 columns × N rows, numeric order), "ז'אנרים" genre filter, radio channels |
| **CatchUp** (קאץ'אפ) | Catch-up TV — search-driven (Hebrew keyboard), or browse by popular/current |
| **ישראלי+** | Israeli content — curated hero + watchlist/recommended rows |
| **סדרות** (Series) | Series catalog — browse by genre |
| **סרטים** (Movies) | Movie catalog — browse by genre |
| **דוקו** (Documentaries) | Documentary catalog |
| **מוזיקה** (Music) | Music content |
| **ילדים ונוער** (Kids) | Kids content |

### Additional UI Elements
- **Search** (🔍 top-right) — text + voice search across all content
- **Profile** (avatar top-right) — account/settings menu
- **Settings** (⚙ gear icon, top-left area)
- **EPG/TV Guide** — accessible from the player view: shows day tabs (היום/אתמול/מחר/חמישי/שני), horizontal program cards, and a bottom channel strip (71-77+)

### Key Views

**"כל הערוצים" (All Channels Grid):**
- 6 channels per row, ordered by number (RTL: 0-5 across top row)
- Each tile shows: channel number, channel logo/name, current program title
- Filter toggle at top: "כל הערוצים" / "ז'אנרים" (All Channels / Genres)
- Numeric sort, flat list (no categories)

**Channel Switching Behavior:**
- yes+ opens directly to the last tuned channel (live player view)
- Player is DRM-protected — screenshots return black frames
- Press BACK from player → returns to main nav tab
- From any tab, typing digits on remote → switches to channel
