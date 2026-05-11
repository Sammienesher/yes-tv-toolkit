---
name: tv-basketball-overlay
description: "Push real-time NBA and Winner League (Israeli basketball) scores to the TV via TvOverlay while Omer watches. Also manages the cron-based Telegram delivery of game updates to the ספורט topic."
version: 2.0.0
author: Sammie
tags: [tv, basketball, nba, winner-league, overlay, notifications, cron, sports]
---

# TV Basketball Overlay

Push NBA and Winner League scores to Omer's TV via TvOverlay. Also runs a cron that checks for live games and sends score updates to the ספורט topic in Sammie HQ.

## When to Use

- Omer says "I'm watching TV" or "I'm watching basketball" or similar
- Omer asks for scores on the TV
- Set up "live mode" when he's settling in for a game night
- Debugging TvOverlay issues on either TV
- Updating or troubleshooting the tv-basketball-live-scores cron job

## Scripts

Two scripts work together, plus one cron job:

### 1. Data Fetcher: `tv-basketball-overlay.py`

Fetches raw data from both sources:

| Source | URL/API | Data |
|--------|---------|------|
| NBA | basketball-reference.com/boxscores/ | Scores, status, period, time |
| Winner League (scheduled/final) | basket.co.il/ws/ws.asmx/Games | Final scores, schedule, round |
| Winner League (live scores) | stats.segevstats.com/realtimestat_heb/ | Real-time scores, quarter-by-quarter, clock |

**⚠️ basket.co.il ws.asmx/Games limitation:** The official `ws.asmx/Games` API only shows final scores — during live games it returns 0-0 (confirmed by live test 08/05/2026). The `game_status` field will still show the game is in progress, but scores will be zeros. For **live** Winner League scores, you MUST use the segevstats API instead (see `references/segevstats-live-api.md`).

**What basket.co.il is good for:** Listing upcoming games, getting their `ExternalID` (which = segevstats `game_id`), fetching final scores after games end, and getting team schedule data.

Output format (pipe-delimited):
```
=== NBA ===
GAME|away|home|away_score|home_score|status|period|time_remaining

=== WINNER ===
GAME|team1|team2|score1|score2|status|round|date|time

=== BEST ===
BEST|formatted_text
```

### 2. Send to TV: `tv-overlay-send.py <tv_ip> [mode]`

Takes the data, formats beautiful Hebrew notifications, sends to TvOverlay.

**Modes:**
- `once` — Send one batch, then exit
- `live` — Poll every 120s, only send on score changes

### 3. Monitor + Cron: `tv-basketball-monitor.py`

Checks calendar for today's basketball games, fetches live scores, pushes to TV. Runs via the `tv-basketball-live-scores` cron job. Also generates the output that the cron agent uses for Telegram delivery.

**Cron schedule:** `*/15 17,18,19,20,21,22,23 * * 1-7` (every 15min during game hours)
**Delivery target:** `telegram:-1003730075054:9631` (ספורט topic)

### 4. Single-Game Live Score: `winner-live-score.py` (created 05/05/2026)

Focused script for pushing a **specific game's** live Winner League score to the TV on a tight interval. Uses the segevstats API for real-time data (quarter, clock, quarter-by-quarter breakdown).

**Created for:** Hapoel Holon vs Ironi Ness Ziona (game ExternalID=218 via basket.co.il API, segevstats game_id=218).

**Key pattern:**
- Takes `ExternalID` from basket.co.il API (not `game_id`)
- Maps segevstats internal team IDs to Hebrew names
- Sends to TvOverlay (no duration parameter)
- Meant to be run as a cron job with `no_agent: true`

### 5. Comprehensive Live Scores: `live-basketball-tv.py` (created 05/05/2026)

Replaces `winner-live-score.py` for general use. Fetches ALL available live basketball scores:
- Winner League live scores from segevstats API (real-time)
- Winner League finished scores from basket.co.il API (for games that ended during the window)

Runs as a cron with `no_agent: true`, schedule `*/5 17-23 * * 1-7`. Delivers `local` (script handles TV push directly).

**Cron pattern for single-game or comprehensive script:**
```yaml
schedule: "*/5 17,18,19,20,21,22,23,0 * * 1-7"
no_agent: true
deliver: local
script: live-basketball-tv.py
```

### 6. Single-Game Cron Setup Pattern

When Omer asks to show a specific game's live score on a fixed interval on TV:

1. **Create** a script in `~/.hermes/scripts/` that:
   - Takes ExternalID from basket.co.il
   - Fetches live score from segevstats API
   - Formats Hebrew notification
   - Sends to TvOverlay (no duration)
2. **Register** cron job with `no_agent: true`, `script: <name>.py`, `deliver: local`
3. **Schedule** during game hours: `*/5 17,18,19,20,21,22,23,0 * * 1-7`

**Winner League game hours:** typically 18:00-23:00 Israel time. Adjust cron window to match.

**Euroleague live scores — working sources (tested 08/05/2026):**

The official Euroleague API and major sports sites block scraping (Cloudflare/Vercel), but two sources work reliably:

| Source | URL Pattern | What works | Notes |
|--------|-------------|------------|-------|
| **SportyTrader** | `sportytrader.com/en/results-live/<team1>-<team2>-<id>/` | Full game details: score, quarter, Q-by-Q, stats, lineups | Works for some games. URL has numeric ID — need to find it. |
| **XScores** | `xscores.com/basketball/match/<team1>-vs-<team2>/<date>/<id>` | Live score, quarter breakdown | Reliable, good data structure |
| **Flashscore** | `flashscore.com` | ❌ Blocked | |
| **Sofascore** | `sofascore.com` | ❌ Blocked | |
| **Euroleague site** | `euroleaguebasketball.net` | ❌ Blocked | |
| **Livescore** | `livescore.com` | ❌ Blocked | |

**Strategy for fetching Euroleague scores:**
1. Search for the game with `web_search` using team names + date + "euroleague"
2. Try `web_extract` on SportyTrader or XScores results
3. Both return clean HTML that parses to markdown with scores, quarters, clock
4. If neither works, try other betting/aggregator sites from search results

**Playoff/Final Four note:** The official `api-live.euroleague.net/v1/results` only covers regular season (game codes up to E2025_99). Playoff/Final Four games require web scraping from the above sources.

## Behavior Rules (from Omer)

### TV Notifications
- Script pushes notifications to the TV via TvOverlay API independently — Telegram delivery is separate
- TV notifications cover: live games, soon-to-start games, recently finished games
- Always send to the correct TV based on where Omer is (see TV Detection below)

### Telegram Delivery (cron job)
- **Do NOT report upcoming games** (SOON/LATER status) via Telegram
- **Do NOT report "no games" or "games scheduled later"** — silence is fine
- Only send Telegram messages when:
  - **Live games** (NOW) exist — one line per game with current score
  - **Recently finished games** (DONE within last hour) exist AND no live games — final scores only
- Be terse: one line per game, no commentary
- All basketball Telegram messages go to the **ספורט topic** (thread ID: 9631)

### Cron Prompt Template
```
Run the tv-basketball-monitor script to check for live basketball games. The script pushes notifications to TV screens itself via TvOverlay — you're here to handle Telegram delivery.

Rules:
1. If there are 0 live games (NOW=0) AND no games ending in the last hour (DONE=0): output nothing.
2. If there are live games (NOW > 0): output a concise line per live game with current score.
3. If there are recently finished games (DONE > 0) AND no live games: output final scores.
4. Do NOT mention upcoming (SOON/LATER) or past games.
5. Be terse. One line per game max. No commentary.
```

## TV Detection

When Omer says he's watching TV, determine which TV:
- **Parents' house:** `100.110.31.103` (parents-living-room)
- **Home:** `hometv` (omer-living-room), resolves to `100.110.31.103` as well but behavior differs
- IPs stored in `android-tv-remote` skill

Send to the appropriate TV based on context (where he is).

## Usage Examples

### One-time scoreboard
```bash
python3 /home/omer/.hermes/scripts/tv-overlay-send.py 100.110.31.103 once
```

### Live mode (polling)
```bash
python3 /home/omer/.hermes/scripts/tv-overlay-send.py hometv live
```

### Run monitor manually (dry-run)
```bash
python3 /home/omer/.hermes/scripts/tv-basketball-monitor.py --dry-run
```

## Notification Design

| # | Title | Content |
|---|-------|---------|
| 1 | 🏀 NBA — [day, date] | All NBA games: finals (🏁), live (🔄), scheduled (⏰) |
| 2 | 🇮🇱 ליגת Winner סל — [date] | All Winner League games, same format |
| 3 | 🔥 המשחקים החמים | 1-2 most interesting matchups |

Duration is NOT sent in the API payload — the TvOverlay app uses its own `notificationDuration` setting (5s by default).

### Format Examples

**Final game:** `🏁 פילדלפיה 109-100 בוסטון`
**Live game:** `🔄 מכבי ת"א 68-65 הפועל ירושלים · רבע 3 4:32`
**Scheduled:** `⏰ פורטלנד @ דנבר · 04:00`

## Live Mode Behavior

- Poll every 120 seconds
- Compare with previous state
- Only send on actual changes (score, period, status)
- When a game hits "Final": extra notification
- Runs until Ctrl+C or stopped by Omer

## Pitfalls

### ⚠️ TvOverlay Parents' TV: Duration Bug
Sending `duration` in the TvOverlay notify API payload (`POST /notify`) on the **parents' TV** causes the overlay to get stuck permanently. The overlay remains on screen indefinitely and won't auto-dismiss.

**Fix:** Omit the `duration` field entirely from the POST payload. Send only `title` and `message`. The app uses its own `notificationDuration` setting (5 seconds by default) in the absence of an API override.

**Affected endpoints:** Both `tv-basketball-monitor.py` and `tv-overlay-send.py` had duration removed from all notification senders. If re-adding duration in the future, only do so for the home TV after verifying it's not affected.

### ⚠️ Empty Duration Value Won't Help
Setting `duration: 0` or any other value still triggers the bug on parents' TV. Only omitting the key entirely works.

### ⚠️ Cron Duplicate Notifications
The monitor script runs every 15 minutes. If the same game stays "SOON" across multiple cron runs, it keeps pushing the same upcoming notification to the TV. The Telegram delivery was updated to suppress this, but the TV still gets them. Not a bug per se, but can be annoying if games are scheduled hours apart.

## Dependencies

Standard library only (Python 3.8+):
- urllib, json, re, html.parser, datetime, time, sys, os, subprocess

## Linked Files

| File | Description |
|------|-------------|
| `references/tvoverlay-api.md` | TvOverlay API endpoints, known bugs, TV inventory |
| `references/segevstats-live-api.md` | SegevStats live score API for Winner League (real-time scores, quarter-by-quarter, endpoints, auth) |

## Single-Game Live Score Cron Pattern

For cases where Omer wants a **specific game's live score** pushed to a specific TV on a fixed interval:

1. **Create** a focused Python script in `~/.hermes/scripts/winner-live-score-<game>.py` that:
   - Takes a game's ExternalID from basket.co.il API
   - Fetches live score from `segevstats.com/realtimestat_heb/get_team_score.php?game_id=<ExternalID>`
   - Formats a Hebrew notification with current score, quarter, and time
   - Sends to TvOverlay at the target TV via `POST /notify`
   - Uses `x-api-key: segev32` header for auth
   - Maps team IDs to Hebrew names internally

2. **Register** a cron job with `no_agent: true` and `script: winner-live-score-<game>.py`:
   - Schedule: `*/5 17,18,19,20,21,22,23,0 * * 1-7` (every 5 min during game hours)
   - Delivery: `local` (script handles TV push, no Telegram needed)
   - The script manages everything — TV push, error handling, formatting

3. **Reference** for game hours: Winner League games typically run 18:00-23:00. Adjust the cron schedule window to match.

**Example:** `winner-live-score.py` (created 05/05/2026) for Hapoel Holon vs Ironi Ness Ziona, game ExternalID=218, parents' TV at 100.110.31.103.

## Prerequisites

- TvOverlay app running on the target TV (port 5001 listening)
- ADB connectivity for verification (optional)
- Internet access for fetching scores
