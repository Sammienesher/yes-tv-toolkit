#!/usr/bin/env python3
"""
TV Basketball Overlay Sender
Fetches basketball data and sends formatted Hebrew notifications to TvOverlay API.

Usage: python3 tv-overlay-send.py <tv_ip> [mode]
  tv_ip: IP or hostname of the TV
  mode: "once" (default) | "live" (poll every 120s)
"""

import subprocess
import sys
import time
import json
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta

ISRAEL_TZ = timezone(timedelta(hours=3))
DATA_SCRIPT = "/home/omer/.hermes/scripts/tv-basketball-overlay.py"

HEBREW_MONTHS = [
    "", "ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני",
    "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"
]
HEBREW_DAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]

HEBREW_TEAMS = {
    "lakers": "לייקרס", "celtics": "סלטיקס", "warriors": "ווריורס",
    "heat": "הית", "bulls": "בולס", "knicks": "ניקס", "nets": "נטס",
    "bucks": "באקס", "76ers": "סיקסרס", "nuggets": "נאגטס",
    "thunder": "תאנדר", "suns": "סאנס", "clippers": "קליפרס",
    "mavericks": "מאבריקס", "spurs": "ספארס", "rockets": "רוקטס",
    "grizzlies": "גריזליז", "pelicans": "פליקנס", "jazz": "ג'אז",
    "kings": "קינגס", "trail blazers": "בלייזרס", "blazers": "בלייזרס",
    "timberwolves": "טימברוולבס", "pacers": "פייסרס", "cavaliers": "קאבס",
    "pistons": "פיסטונס", "raptors": "ראפטורס", "magic": "מאג'יק",
    "hawks": "הוקס", "hornets": "הורנטס", "wizards": "ויזארדס",
}


def hebrew_date(dt=None):
    if dt is None:
        dt = datetime.now(ISRAEL_TZ)
    day_name = HEBREW_DAYS[dt.weekday()]
    month_name = HEBREW_MONTHS[dt.month]
    return f"יום {day_name}, {dt.day} ב{month_name}"


def team_heb(name):
    nl = name.lower()
    for eng, heb in HEBREW_TEAMS.items():
        if eng in nl:
            return heb
    return name


# ---------------------------------------------------------------------------
# Data fetching & parsing
# ---------------------------------------------------------------------------

def fetch_data():
    """Run the data script and return its stdout. Exits with code 1 on failure."""
    try:
        result = subprocess.run(
            [sys.executable, DATA_SCRIPT],
            capture_output=True, text=True, timeout=60
        )
    except subprocess.TimeoutExpired:
        print("ERROR: Data script timed out", flush=True)
        sys.exit(1)
    except FileNotFoundError:
        print(f"ERROR: Data script not found: {DATA_SCRIPT}", flush=True)
        sys.exit(1)

    if result.returncode != 0:
        print(f"ERROR: Data script failed (exit {result.returncode})", flush=True)
        if result.stderr:
            print(result.stderr, flush=True)
        sys.exit(1)

    return result.stdout


def parse_output(raw):
    """Parse the data script output into nba_games, winner_games, best_lines."""
    sections = {"NBA": [], "WINNER": [], "BEST": []}
    current = None

    for line in raw.splitlines():
        line = line.strip()
        if line == "=== NBA ===":
            current = "NBA"
        elif line == "=== WINNER ===":
            current = "WINNER"
        elif line == "=== BEST ===":
            current = "BEST"
        elif current and line:
            sections[current].append(line)

    nba_games = []
    for line in sections["NBA"]:
        if line.startswith("GAME|"):
            parts = line.split("|")
            if len(parts) >= 8:
                nba_games.append({
                    "away": parts[1], "home": parts[2],
                    "away_score": parts[3], "home_score": parts[4],
                    "status": parts[5], "period": parts[6], "time": parts[7],
                })

    winner_games = []
    for line in sections["WINNER"]:
        if line.startswith("GAME|"):
            parts = line.split("|")
            if len(parts) >= 9:
                winner_games.append({
                    "team1": parts[1], "team2": parts[2],
                    "score1": parts[3], "score2": parts[4],
                    "status": parts[5], "round": parts[6],
                    "date": parts[7], "time": parts[8],
                })

    best_lines = []
    for line in sections["BEST"]:
        if line.startswith("BEST|"):
            best_lines.append(line[5:])

    return nba_games, winner_games, best_lines


# ---------------------------------------------------------------------------
# Notification formatting
# ---------------------------------------------------------------------------

def format_nba_game_line(g):
    away = team_heb(g["away"])
    home = team_heb(g["home"])
    status = g["status"]
    ascore = g["away_score"]
    hscore = g["home_score"]
    period = g["period"]
    t = g["time"]

    if status == "Final":
        suffix = f"/OT" if period == "OT" else ""
        return f"🏁 {away} {ascore}-{hscore} {home}{suffix}"
    elif status == "In Progress":
        period_txt = period or ""
        time_txt = f" {t}" if t and t != "Halftime" else (" הפסקה" if t == "Halftime" else "")
        return f"🔄 {away} {ascore}-{hscore} {home} · {period_txt}{time_txt}"
    else:
        time_txt = f" · {t}" if t else ""
        return f"⏰ {away} @ {home}{time_txt}"


def format_winner_game_line(g):
    t1 = g["team1"]
    t2 = g["team2"]
    s1 = g["score1"]
    s2 = g["score2"]
    status = g["status"]
    t = g["time"]

    if status == "Final":
        return f"🏁 {t1} {s1}-{s2} {t2}"
    elif status == "In Progress":
        return f"🔄 {t1} {s1}-{s2} {t2} · חי"
    else:
        time_txt = f" · {t}" if t else ""
        return f"⏰ {t1} @ {t2}{time_txt}"


def build_notifications(nba_games, winner_games, best_lines):
    date_str = hebrew_date()
    notifications = []

    # Notification 1: NBA
    if nba_games:
        lines = [format_nba_game_line(g) for g in nba_games]
        notifications.append({
            "title": f"🏀 NBA — {date_str}",
            "message": "\n".join(lines),
        })

    # Notification 2: Winner League
    if winner_games:
        lines = [format_winner_game_line(g) for g in winner_games]
        notifications.append({
            "title": f"🇮🇱 ליגת Winner סל — {date_str}",
            "message": "\n".join(lines),
        })

    # Notification 3: Best games (optional)
    if best_lines:
        notifications.append({
            "title": "🔥 המשחקים החמים",
            "message": "\n".join(best_lines[:2]),
        })

    return notifications


# ---------------------------------------------------------------------------
# TV Overlay API
# ---------------------------------------------------------------------------

def send_notification(tv_ip, notif):
    """Send a single notification to TvOverlay. Returns True on success."""
    url = f"http://{tv_ip}:5001/notify"
    payload = json.dumps(notif).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = resp.status
            print(f"  → sent '{notif['title']}' ({status})", flush=True)
            return True
    except urllib.error.URLError as e:
        print(f"ERROR: TV unreachable at {tv_ip}: {e.reason}", flush=True)
        return False
    except Exception as e:
        print(f"ERROR: Failed to send notification: {e}", flush=True)
        return False


def send_batch(tv_ip, notifications, gap_seconds=3):
    """Send a list of notifications with a gap between them."""
    for i, notif in enumerate(notifications):
        ok = send_notification(tv_ip, notif)
        if not ok:
            sys.exit(2)
        if i < len(notifications) - 1:
            time.sleep(gap_seconds)


# ---------------------------------------------------------------------------
# Live mode state comparison
# ---------------------------------------------------------------------------

def game_state_key(g, is_nba):
    if is_nba:
        return f"{g['away']}|{g['home']}|{g['away_score']}|{g['home_score']}|{g['status']}|{g['period']}"
    else:
        return f"{g['team1']}|{g['team2']}|{g['score1']}|{g['score2']}|{g['status']}"


def states_changed(prev_nba, prev_winner, cur_nba, cur_winner):
    prev_keys = set(game_state_key(g, True) for g in (prev_nba or []))
    cur_keys = set(game_state_key(g, True) for g in (cur_nba or []))
    if prev_keys != cur_keys:
        return True
    prev_keys = set(game_state_key(g, False) for g in (prev_winner or []))
    cur_keys = set(game_state_key(g, False) for g in (cur_winner or []))
    return prev_keys != cur_keys


def find_new_finals(prev_nba, cur_nba):
    """Return list of games that just became Final."""
    prev_finals = set()
    for g in (prev_nba or []):
        if g["status"] == "Final":
            prev_finals.add(f"{g['away']}|{g['home']}")

    new_finals = []
    for g in (cur_nba or []):
        key = f"{g['away']}|{g['home']}"
        if g["status"] == "Final" and key not in prev_finals:
            new_finals.append(g)
    return new_finals


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def mode_once(tv_ip):
    print(f"[{datetime.now(ISRAEL_TZ).strftime('%H:%M:%S')}] Fetching data...", flush=True)
    raw = fetch_data()
    nba_games, winner_games, best_lines = parse_output(raw)

    print(f"  NBA games: {len(nba_games)}, Winner games: {len(winner_games)}, Best: {len(best_lines)}", flush=True)

    notifications = build_notifications(nba_games, winner_games, best_lines)
    if not notifications:
        print("No games to display.", flush=True)
        return

    print(f"Sending {len(notifications)} notification(s) to {tv_ip}...", flush=True)
    send_batch(tv_ip, notifications)
    print("Done.", flush=True)


def mode_live(tv_ip):
    print(f"Live mode — polling every 120s. Press Ctrl+C to stop.", flush=True)
    prev_nba, prev_winner = None, None

    while True:
        ts = datetime.now(ISRAEL_TZ).strftime("%H:%M:%S")
        print(f"[{ts}] Fetching data...", flush=True)

        try:
            raw = fetch_data()
        except SystemExit:
            print("Data fetch failed, retrying in 120s.", flush=True)
            time.sleep(120)
            continue

        nba_games, winner_games, best_lines = parse_output(raw)
        print(f"  NBA: {len(nba_games)}, Winner: {len(winner_games)}", flush=True)

        if prev_nba is None:
            # First run — always send
            print("  First run, sending initial notifications.", flush=True)
            notifications = build_notifications(nba_games, winner_games, best_lines)
            if notifications:
                send_batch(tv_ip, notifications)
        else:
            changed = states_changed(prev_nba, prev_winner, nba_games, winner_games)
            new_finals = find_new_finals(prev_nba, nba_games)

            if new_finals:
                for g in new_finals:
                    away_h = team_heb(g["away"])
                    home_h = team_heb(g["home"])
                    winner_h = away_h if (g["away_score"] or "0") > (g["home_score"] or "0") else home_h
                    try:
                        winner_h = away_h if int(g["away_score"]) > int(g["home_score"]) else home_h
                    except (ValueError, TypeError):
                        pass
                    send_notification(tv_ip, {
                        "title": "🏁 Final!",
                        "message": f"{away_h} {g['away_score']}-{g['home_score']} {home_h}\n{winner_h} ניצחו!",
                    })
                    time.sleep(2)

            if changed:
                print("  State changed, sending update.", flush=True)
                notifications = build_notifications(nba_games, winner_games, best_lines)
                if notifications:
                    send_batch(tv_ip, notifications)
            else:
                print("  No changes.", flush=True)

        prev_nba = nba_games
        prev_winner = winner_games

        time.sleep(120)


def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <tv_ip> [once|live]", file=sys.stderr)
        sys.exit(1)

    tv_ip = sys.argv[1]
    mode = sys.argv[2].lower() if len(sys.argv) >= 3 else "once"

    if mode == "live":
        try:
            mode_live(tv_ip)
        except KeyboardInterrupt:
            print("\nStopped.", flush=True)
    elif mode == "once":
        mode_once(tv_ip)
    else:
        print(f"Unknown mode '{mode}'. Use 'once' or 'live'.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
