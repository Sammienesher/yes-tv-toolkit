# yes TV Toolkit

A complete TV toolchain for Israeli yes satellite TV: remote control via ADB, EPG queries via SQLite, live basketball score overlays, and channel switching.

## What's Inside

| Component | Description |
|-----------|-------------|
| **yes-tv** | Channel mapping (147 channels), EPG SQLite DB, what's-on queries |
| **android-tv-remote** | ADB-based remote control, app launching, screenshot capture |
| **tv-basketball-overlay** | NBA + Winner League live scores pushed to TV via TvOverlay |
| **epg_db.py** | XMLTV → SQLite indexer for fast TV guide queries |
| **yes_channels.json** | Complete yes channel number→name mapping |

## Skills

- `skills/yes-tv.md` — Channel lookup, EPG queries (`now`, `range`), daily refresh
- `skills/android-tv-remote.md` — ADB key events, app launch, TvOverlay API
- `skills/tv-basketball-overlay.md` — Live basketball scores, cron-based monitoring, TV push

## Quick Start

```bash
# Index EPG into SQLite
python3 scripts/epg_db.py index

# What's on channel 13 now?
python3 scripts/epg_db.py now 13

# What's on between 19:00-21:00?
python3 scripts/epg_db.py range 13 19 21

# List all channels
python3 scripts/epg_db.py channels
```

## Dependencies

- ADB (for TV remote control)
- Python 3.8+ (standard library only)
- TvOverlay app on Android TV (for score overlays)
