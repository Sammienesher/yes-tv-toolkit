#!/usr/bin/env python3
"""
TV Basketball Monitor
Checks calendar for live/upcoming basketball, fetches scores, notifies TV.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ISRAEL_TZ = timezone(timedelta(hours=3))
PARENTS_TV = "100.110.31.103"
FINGERPRINT_FILE = Path.home() / ".hermes" / "data" / "tv_basketball_fingerprint.txt"
DATA_SCRIPT = "/home/omer/.hermes/scripts/tv-basketball-overlay.py"
UPCOMING_WINDOW_MIN = 60
RECENT_WINDOW_MIN = 60


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------

def run_calendar():
    try:
        result = subprocess.run(
            ["gws", "calendar", "+agenda", "--calendar", "Live Games", "--today"],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "unknown error").strip()
            print(f"CALENDAR_ERROR: {err}")
            return None
        return result.stdout
    except FileNotFoundError:
        print("CALENDAR_ERROR: gws command not found")
        return None
    except subprocess.TimeoutExpired:
        print("CALENDAR_ERROR: timed out")
        return None
    except Exception as e:
        print(f"CALENDAR_ERROR: {e}")
        return None


def parse_datetime_field(dt_str, today):
    """
    Parse a datetime field from gws table output into an aware datetime.
    Handles:
      - "2026-05-04T18:00:00+03:00"  (ISO with offset)
      - "2026-05-04 18:00:00"         (naive datetime, assumed Israel TZ)
      - "18:00" or "18:00:00"         (time only, assumed today Israel TZ)
    """
    dt_str = dt_str.strip()
    if not dt_str:
        return None

    # ISO format with timezone offset: 2026-05-04T18:00:00+03:00
    try:
        return datetime.fromisoformat(dt_str)
    except ValueError:
        pass

    # "2026-05-04 18:00:00" naive datetime
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            naive = datetime.strptime(dt_str, fmt)
            return naive.replace(tzinfo=ISRAEL_TZ)
        except ValueError:
            continue

    # Time-only: "18:00" or "18:00:00"
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t = datetime.strptime(dt_str, fmt)
            return today.replace(hour=t.hour, minute=t.minute, second=t.second, microsecond=0)
        except ValueError:
            continue

    return None


def parse_calendar_output(raw):
    """
    Parse gws calendar +agenda table output.
    The table has a header row: calendar  end  location  start  summary
    (whitespace/tab separated).
    Returns list of event dicts with keys: summary, start, end, channel.
    Filters to basketball events (כדורסל in summary).
    """
    if not raw:
        return []

    now = datetime.now(ISRAEL_TZ)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    lines = raw.splitlines()

    # Find header row
    header_idx = None
    col_indices = {}
    for i, line in enumerate(lines):
        # Detect header by presence of required column names
        lower = line.lower()
        if "calendar" in lower and "start" in lower and "summary" in lower:
            header_idx = i
            # Split on 2+ spaces or tabs to get columns
            parts = re.split(r"\t|  +", line.strip())
            for j, p in enumerate(parts):
                col_indices[p.strip().lower()] = j
            break

    if header_idx is None or "start" not in col_indices or "summary" not in col_indices:
        return []

    events = []
    for line in lines[header_idx + 1:]:
        line_stripped = line.strip()
        if not line_stripped:
            continue
        # Skip separator lines (e.g. dashes)
        if re.match(r'^[-=\s]+$', line_stripped):
            continue

        parts = re.split(r"\t|  +", line_stripped)
        # Pad to ensure we have enough columns
        while len(parts) <= max(col_indices.values()):
            parts.append("")

        summary_idx = col_indices.get("summary")
        start_idx = col_indices.get("start")
        end_idx = col_indices.get("end")
        location_idx = col_indices.get("location")

        summary = parts[summary_idx].strip() if summary_idx is not None and summary_idx < len(parts) else ""
        start_raw = parts[start_idx].strip() if start_idx is not None and start_idx < len(parts) else ""
        end_raw = parts[end_idx].strip() if end_idx is not None and end_idx < len(parts) else ""
        channel = parts[location_idx].strip() if location_idx is not None and location_idx < len(parts) else ""

        if not summary:
            continue

        start_dt = parse_datetime_field(start_raw, today)
        end_dt = parse_datetime_field(end_raw, today)

        if start_dt and not end_dt:
            end_dt = start_dt + timedelta(hours=2, minutes=30)

        events.append({
            "summary": summary,
            "start": start_dt,
            "end": end_dt,
            "channel": channel,
        })

    # Filter basketball events
    return [ev for ev in events if "כדורסל" in ev.get("summary", "")]


def classify_event(ev, now):
    """Return 'NOW', 'SOON', 'LATER', 'DONE', or 'PAST'."""
    start = ev.get("start")
    end = ev.get("end")
    if not start:
        return "LATER"

    if not end:
        end = start + timedelta(hours=2, minutes=30)

    if start <= now <= end:
        return "NOW"
    if now < start:
        mins_until = (start - now).total_seconds() / 60
        return "SOON" if mins_until <= 60 else "LATER"
    # now > end
    mins_since = (now - end).total_seconds() / 60
    return "DONE" if mins_since <= 60 else "PAST"


def split_teams(summary):
    """Split game summary into (team1, team2). Returns (summary, '') if can't split."""
    for sep in [" נגד ", " vs ", " - "]:
        if sep in summary:
            parts = summary.split(sep, 1)
            return parts[0].strip(), parts[1].strip()
    return summary, ""


# ---------------------------------------------------------------------------
# Score data
# ---------------------------------------------------------------------------

def fetch_scores():
    """Run tv-basketball-overlay.py and parse output. Returns (nba_games, winner_games)."""
    try:
        result = subprocess.run(
            [sys.executable, DATA_SCRIPT],
            capture_output=True, text=True, timeout=60
        )
        raw = result.stdout
    except subprocess.TimeoutExpired:
        return None, None
    except Exception:
        return None, None

    sections = {"NBA": [], "WINNER": []}
    current = None

    for line in raw.splitlines():
        line = line.strip()
        if line == "=== NBA ===":
            current = "NBA"
        elif line == "=== WINNER ===":
            current = "WINNER"
        elif line == "=== BEST ===":
            current = None
        elif current and line:
            sections[current].append(line)

    nba_games = []
    for line in sections["NBA"]:
        if line.startswith("GAME|"):
            p = line.split("|")
            if len(p) >= 8:
                nba_games.append({
                    "away": p[1], "home": p[2],
                    "away_score": p[3], "home_score": p[4],
                    "status": p[5], "period": p[6], "time": p[7],
                })

    winner_games = []
    for line in sections["WINNER"]:
        if line.startswith("GAME|"):
            p = line.split("|")
            if len(p) >= 9:
                winner_games.append({
                    "team1": p[1], "team2": p[2],
                    "score1": p[3], "score2": p[4],
                    "status": p[5], "round": p[6],
                    "date": p[7], "time": p[8],
                })

    return nba_games, winner_games


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def normalize(name):
    return re.sub(r"\s+", " ", name.strip().lower())


def teams_match(cal_summary, score_team1, score_team2):
    """Fuzzy match calendar summary against score team names."""
    summary_n = normalize(cal_summary)
    t1_n = normalize(score_team1)
    t2_n = normalize(score_team2)

    def words_overlap(a, b):
        wa = set(w for w in a.split() if len(w) > 2)
        wb = set(w for w in b.split() if len(w) > 2)
        return bool(wa & wb)

    return words_overlap(summary_n, t1_n) or words_overlap(summary_n, t2_n)


def find_matching_winner_game(ev_summary, winner_games):
    """Find the best matching Winner League game for a calendar event."""
    for g in winner_games:
        if teams_match(ev_summary, g["team1"], g["team2"]):
            return g
    return None


def find_matching_nba_game(ev_summary, nba_games):
    """Find the best matching NBA game for a calendar event."""
    for g in nba_games:
        if teams_match(ev_summary, g["away"], g["home"]):
            return g
        if teams_match(ev_summary, g["home"], g["away"]):
            return g
    return None


# ---------------------------------------------------------------------------
# TV notification
# ---------------------------------------------------------------------------

def send_notification(tv_ip, title, message, duration=8000):
    """POST notification to TvOverlay. Returns True on success."""
    url = f"http://{tv_ip}:5001/notify"
    payload = json.dumps({"title": title, "message": message}).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status < 300
    except Exception as e:
        print(f"TV_ERROR: {tv_ip}: {e}", file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# Notification builders
# ---------------------------------------------------------------------------

def build_live_notification(ev, score_game, league):
    """Build notification payload for a live game."""
    summary = ev["summary"]
    channel = ev.get("channel", "")

    if score_game and league == "WINNER":
        t1 = score_game["team1"]
        t2 = score_game["team2"]
        s1 = score_game["score1"]
        s2 = score_game["score2"]
        status = score_game["status"]
        title = f"🏀 כדורסל חי — ליגת Winner"
        if status == "In Progress" and s1 and s2:
            msg = f"{t1} {s1} — {s2} {t2}\n🔴 משחק חי!"
        elif status == "Final":
            msg = f"{t1} {s1} — {s2} {t2}\n🏁 סיים"
        else:
            msg = f"{t1} נגד {t2}\n🔴 משחק חי!"
    elif score_game and league == "NBA":
        away = score_game["away"]
        home = score_game["home"]
        ascore = score_game["away_score"]
        hscore = score_game["home_score"]
        period = score_game["period"]
        title = f"🏀 NBA חי"
        if ascore and hscore:
            period_txt = f" · {period}" if period else ""
            msg = f"{away} {ascore} — {hscore} {home}{period_txt}\n🔴 משחק חי!"
        else:
            msg = f"{away} נגד {home}\n🔴 משחק חי!"
    else:
        title = "🏀 כדורסל חי"
        msg = summary
        if channel:
            msg += f"\n📺 {channel}"

    return title, msg


def build_upcoming_notification(ev):
    summary = ev["summary"]
    start = ev["start"]
    channel = ev.get("channel", "")
    start_str = start.strftime("%H:%M") if start else "?"
    title = "🏀 משחק כדורסל עומד להתחיל"
    msg = f"{summary}\n⏰ מתחיל ב-{start_str}"
    if channel:
        msg += f"\n📺 {channel}"
    return title, msg


def build_recent_notification(ev, score_game, league):
    summary = ev["summary"]

    if score_game and league == "WINNER":
        t1 = score_game["team1"]
        t2 = score_game["team2"]
        s1 = score_game["score1"]
        s2 = score_game["score2"]
        title = "🏀 תוצאה סופית — ליגת Winner"
        msg = f"{t1} {s1} — {s2} {t2}"
    elif score_game and league == "NBA":
        away = score_game["away"]
        home = score_game["home"]
        ascore = score_game["away_score"]
        hscore = score_game["home_score"]
        title = "🏀 תוצאה סופית — NBA"
        msg = f"{away} {ascore} — {hscore} {home}"
    else:
        title = "🏀 תוצאה סופית"
        msg = summary

    return title, msg


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def resolve_tv_ip(args):
    if args.tv:
        tv = args.tv.strip()
        named = {
            "hometv": "100.110.31.103",
            "parents": "100.110.31.103",
        }
        return named.get(tv.lower(), tv)
    return os.environ.get("TV_IP", PARENTS_TV)


def clean_team_name(t):
    """Strip 'כדורסל : ' / 'כדורסל ' prefix."""
    for prefix in ["כדורסל : ", "כדורסל: ", "כדורסל "]:
        if t.startswith(prefix):
            return t[len(prefix):]
    return t


def format_score_line(status, icon, team1, team2, start_str, channel, score_game, league):
    """Return a formatted game line, embedding score when available."""
    t1 = clean_team_name(team1)
    chan_str = f"📺 {channel}" if channel else ""

    def _parts(*pieces):
        return " | ".join(p for p in pieces if p)

    if score_game and status in ("NOW",) and league == "WINNER":
        s1, s2 = score_game["score1"], score_game["score2"]
        st1, st2 = score_game["team1"], score_game["team2"]
        score_txt = f"{st1} {s1} — {s2} {st2}" if (s1 and s2) else f"{st1} נגד {st2}"
        return f"{icon} {_parts(score_txt, '🔴 חי!', chan_str)}"

    if score_game and status in ("NOW",) and league == "NBA":
        ascore, hscore = score_game["away_score"], score_game["home_score"]
        away, home = score_game["away"], score_game["home"]
        period = score_game.get("period", "")
        if ascore and hscore:
            period_txt = f" · {period}" if period else ""
            score_txt = f"{away} {ascore} — {hscore} {home}{period_txt}"
        else:
            score_txt = f"{away} נגד {home}"
        return f"{icon} {_parts(score_txt, '🔴 חי!', chan_str)}"

    if score_game and status in ("DONE", "PAST") and league == "WINNER":
        s1, s2 = score_game["score1"], score_game["score2"]
        st1, st2 = score_game["team1"], score_game["team2"]
        return f"{icon} {_parts(f'{st1} {s1} — {s2} {st2}', chan_str)}"

    if score_game and status in ("DONE", "PAST") and league == "NBA":
        ascore, hscore = score_game["away_score"], score_game["home_score"]
        away, home = score_game["away"], score_game["home"]
        return f"{icon} {_parts(f'{away} {ascore} — {hscore} {home}', chan_str)}"

    # Future game or no score available
    team_label = f"{t1} 🆚 {team2}" if team2 else t1
    time_str = f"⏰ {start_str}" if start_str else ""
    return f"{icon} {_parts(team_label, time_str, chan_str)}"


def main():
    parser = argparse.ArgumentParser(description="Basketball monitor — calendar + scores → TV")
    parser.add_argument("--tv", help="TV IP or name (hometv, parents)")
    parser.add_argument("--dry-run", action="store_true", help="Print notifications without sending")
    args = parser.parse_args()

    tv_ip = resolve_tv_ip(args)
    now = datetime.now(ISRAEL_TZ)

    # Step 1: Calendar
    cal_raw = run_calendar()
    if cal_raw is None:
        sys.exit(1)

    basketball_events = parse_calendar_output(cal_raw)

    counts = {"NOW": 0, "SOON": 0, "LATER": 0, "DONE": 0, "PAST": 0}
    classified = []
    for ev in basketball_events:
        status = classify_event(ev, now)
        counts[status] += 1
        classified.append((status, ev))

    total = len(basketball_events)

    if total == 0:
        print("אין משחקי כדורסל היום 🏀")
        sys.exit(0)

    # Step 2: Always fetch scores (best-effort)
    nba_games, winner_games = fetch_scores()
    nba_games = nba_games or []
    winner_games = winner_games or []

    # Step 3: Build output — only upcoming/active games, no past
    ACTIVE_STATUSES = {"NOW", "SOON", "LATER"}
    active_events = [(s, ev) for s, ev in classified if s in ACTIVE_STATUSES]
    status_icons = {"NOW": "🔴", "SOON": "🟡", "LATER": "🔵"}

    if not active_events:
        sys.exit(0)

    lines = ["🏀 **משחקי היום:**\n"]
    for status, ev in active_events:
        summary = ev.get("summary", "")
        team1, team2 = split_teams(summary)
        start_str = ev["start"].strftime("%H:%M") if ev.get("start") else ""
        channel = ev.get("channel", "")
        icon = status_icons.get(status, "🔵")

        is_nba = any(kw in summary.lower() for kw in ["nba", "אן-בי-אי"])
        if is_nba:
            score_game = find_matching_nba_game(summary, nba_games)
            league = "NBA"
        else:
            score_game = find_matching_winner_game(summary, winner_games)
            league = "WINNER"

        lines.append(format_score_line(status, icon, team1, team2, start_str, channel, score_game, league))

    active_now = sum(1 for s, _ in active_events if s == "NOW")
    active_soon = sum(1 for s, _ in active_events if s == "SOON")
    active_later = sum(1 for s, _ in active_events if s == "LATER")
    lines.append(f"\n📊 סה\"כ {len(active_events)} משחקים | {active_now} חיים, {active_soon} בקרוב, {active_later} בהמשך")

    output = "\n".join(lines)
    new_hash = hashlib.sha256(output.encode()).hexdigest()
    old_hash = FINGERPRINT_FILE.read_text().strip() if FINGERPRINT_FILE.exists() else None
    if new_hash == old_hash:
        pass  # identical to last run — suppress output
    else:
        print(output)
        FINGERPRINT_FILE.parent.mkdir(parents=True, exist_ok=True)
        FINGERPRINT_FILE.write_text(new_hash)

    # Step 4: TV notifications for NOW/SOON (and DONE when nothing live)
    now_events = [(s, ev) for s, ev in classified if s == "NOW"]
    soon_events = [(s, ev) for s, ev in classified if s == "SOON"]
    done_events = [(s, ev) for s, ev in classified if s == "DONE"]

    notifications = []

    for _, ev in now_events:
        summary = ev["summary"]
        is_nba = any(kw in summary.lower() for kw in ["nba", "אן-בי-אי"])
        score_game = find_matching_nba_game(summary, nba_games) if is_nba else find_matching_winner_game(summary, winner_games)
        league = "NBA" if is_nba else "WINNER"
        title, msg = build_live_notification(ev, score_game, league)
        notifications.append((title, msg, 10000))

    for _, ev in soon_events:
        title, msg = build_upcoming_notification(ev)
        notifications.append((title, msg, 8000))

    if not now_events and not soon_events:
        for _, ev in done_events:
            summary = ev["summary"]
            is_nba = any(kw in summary.lower() for kw in ["nba", "אן-בי-אי"])
            score_game = find_matching_nba_game(summary, nba_games) if is_nba else find_matching_winner_game(summary, winner_games)
            league = "NBA" if is_nba else "WINNER"
            title, msg = build_recent_notification(ev, score_game, league)
            notifications.append((title, msg, 8000))

    import time
    sent = 0
    for i, (title, msg, duration) in enumerate(notifications):
        if args.dry_run:
            print(f"[DRY-RUN] → {tv_ip}: {title!r}")
            print(f"  {msg}")
            sent += 1
        else:
            ok = send_notification(tv_ip, title, msg, duration)
            if ok:
                sent += 1
            if i < len(notifications) - 1:
                time.sleep(3)

    if sent > 0:
        print(f"נשלחו {sent} התראות למסך 📺")


if __name__ == "__main__":
    main()
