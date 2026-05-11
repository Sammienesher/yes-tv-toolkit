#!/usr/bin/env python3
"""
Live Basketball Scores for TV — cross-checks calendar first, then pushes live scores to TV.
"""
import json
import re
import subprocess
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta

TV_IP = "100.110.31.103"
WL_EXTERNAL_ID = "218"
ISRAEL_TZ = timezone(timedelta(hours=3))

# ---- Calendar check --------------------------------------------------------

def run_calendar():
    try:
        result = subprocess.run(
            ["gws", "calendar", "+agenda", "--calendar", "Live Games", "--today"],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode != 0:
            return None
        return result.stdout
    except Exception:
        return None


def parse_datetime_field(dt_str, today):
    dt_str = dt_str.strip()
    if not dt_str:
        return None
    try:
        return datetime.fromisoformat(dt_str)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(dt_str, fmt).replace(tzinfo=ISRAEL_TZ)
        except ValueError:
            continue
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t = datetime.strptime(dt_str, fmt)
            return today.replace(hour=t.hour, minute=t.minute, second=t.second, microsecond=0)
        except ValueError:
            continue
    return None


def has_live_basketball():
    """Return True if there's a basketball event currently live in the calendar."""
    raw = run_calendar()
    if not raw:
        return False

    now = datetime.now(ISRAEL_TZ)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    lines = raw.splitlines()

    # Find header
    header_idx = None
    col_idx = {}
    for i, line in enumerate(lines):
        lower = line.lower()
        if "calendar" in lower and "start" in lower and "summary" in lower:
            header_idx = i
            parts = re.split(r"\t|  +", line.strip())
            for j, p in enumerate(parts):
                col_idx[p.strip().lower()] = j
            break

    if header_idx is None or "start" not in col_idx or "summary" not in col_idx:
        return False

    for line in lines[header_idx + 1:]:
        s = line.strip()
        if not s or re.match(r'^[=\-\s]+$', s):
            continue
        parts = re.split(r"\t|  +", s)
        while len(parts) <= max(col_idx.values()):
            parts.append("")

        summary = parts[col_idx.get("summary", 0)].strip() if col_idx.get("summary", 0) < len(parts) else ""
        if "כדורסל" not in summary:
            continue

        start_raw = parts[col_idx.get("start", 0)].strip() if col_idx.get("start", 0) < len(parts) else ""
        end_raw = parts[col_idx.get("end", 0)].strip() if col_idx.get("end", 0) < len(parts) else ""

        start_dt = parse_datetime_field(start_raw, today)
        if not start_dt:
            continue
        end_dt = parse_datetime_field(end_raw, today) if end_raw else start_dt + timedelta(hours=2, minutes=30)

        if start_dt <= now <= end_dt:
            return True

    return False


# ---- Data fetching ---------------------------------------------------------

def api_get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.read().decode("utf-8"), None
    except Exception as e:
        return None, str(e)


def fetch_live_winner_score():
    body, err = api_get(
        f"https://stats.segevstats.com/realtimestat_heb/get_team_score.php?game_id={WL_EXTERNAL_ID}",
        headers={"x-api-key": "segev32", "content-type": "application/json", "cache-control": "no-cache"},
    )
    if err or not body:
        return None, err

    try:
        data = json.loads(body)
    except Exception:
        return None, "JSON parse error"

    if not data or data.get("error") or not data.get("result", {}).get("boxscore"):
        return None, "No data"

    gi = data["result"]["boxscore"].get("gameInfo", {})
    if gi.get("gameFinished", True):
        return None, "Game finished"

    home_score = gi.get("homeScore", "0")
    away_score = gi.get("awayScore", "0")
    current_q = gi.get("currentQuarter", 1)
    time_m = gi.get("currentQuarterTime", {}).get("m", 0)
    time_s = gi.get("currentQuarterTime", {}).get("s", 0)
    home_q = gi.get("homeQuarterScores", [])
    away_q = gi.get("awayQuarterScores", [])

    TM = {}
    TM["5"] = '\u05d4\u05e4\u05d5\u05e2\u05dc \u05d7\u05d5\u05dc\u05d5\u05df'
    TM["9"] = '\u05e2\u05d9\u05e8\u05d5\u05e0\u05d9 \u05e0\u05e1 \u05e6\u05d9\u05d5\u05e0\u05d4'
    TM["1"] = '\u05d4\u05e4\u05d5\u05e2\u05dc \u05ea\"\u05d0'
    TM["2"] = '\u05de\u05db\u05d1\u05d9 \u05ea\"\u05d0'
    TM["3"] = '\u05d4\u05e4\u05d5\u05e2\u05dc \u05d9-\u05dd'
    TM["4"] = '\u05d4\u05e4\u05d5\u05e2\u05dc \u05d4\u05e2\u05de\u05e7'
    TM["6"] = '\u05d1\u05e0\u05d9 \u05d4\u05e8\u05e6\u05dc\u05d9\u05d4'
    TM["10"] = '\u05d4\u05e4\u05d5\u05e2\u05dc \u05d1\"\u05e9'
    TM["11"] = '\u05d0\u05dc\u05d9\u05e6\u05d5\u05e8 \u05e0\u05ea\u05e0\u05d9\u05d4'
    TM["12"] = '\u05e7\u05e8\u05d9\u05d9\u05ea \u05d0\u05ea\u05d0'
    TM["13"] = '\u05d2\u05dc\u05d9\u05dc \u05e2\u05dc\u05d9\u05d5\u05df'
    TM["14"] = '\u05de\u05db\u05d1\u05d9 \u05e8\u05e2\u05e0\u05e0\u05d4'
    TM["7"] = '\u05de\u05db\u05d1\u05d9 \u05e8\u05d0\u05e9\u05dc\"\u05e6'
    TM["8"] = '\u05de\u05db\u05d1\u05d9 \u05e8\u05de\u05ea \u05d2\u05df'
    home_name = TM.get(gi.get("homeTeamId", ""), "")
    away_name = TM.get(gi.get("awayTeamId", ""), "")

    qs = []
    for i in range(len(home_q)):
        hs = int(home_q[i]) if home_q[i] else 0
        av = int(away_q[i]) if i < len(away_q) and away_q[i] else 0
        if hs > 0 or av > 0:
            qs.append(f"ר{i+1}: {hs}-{av}")

    return {
        "home_name": home_name, "away_name": away_name,
        "home_score": home_score, "away_score": away_score,
        "quarter": current_q, "time_m": time_m, "time_s": time_s,
        "quarters": " | ".join(qs),
    }, None


# ---- TV output -------------------------------------------------------------

def send_to_tv(title, message):
    payload = json.dumps({"title": title, "message": message}).encode("utf-8")
    req = urllib.request.Request(
        f"http://{TV_IP}:5001/notify", data=payload,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status < 300
    except Exception as e:
        print(f"TV_ERROR: {e}", file=sys.stderr)
        return False


# ---- Main ------------------------------------------------------------------

def main():
    # Gate: only send if there's a live basketball game in the calendar
    if not has_live_basketball():
        print("NO_LIVE_GAMES — calendar shows no live basketball right now")
        sys.exit(0)

    lines = []

    live, err = fetch_live_winner_score()
    if live:
        lines.append(
            f'🇮🇱 {live["home_name"]} {live["home_score"]} — '
            f'{live["away_score"]} {live["away_name"]}\n'
            f'   רבע {live["quarter"]} | {live["time_m"]}:{live["time_s"]:02d}'
        )
        if live["quarters"]:
            lines.append(f'   ({live["quarters"]})')

    if not lines:
        print("LIVE_GAMES_IN_CALENDAR but no scores available")
        sys.exit(0)

    title = "🏀 תוצאות כדורסל חיות"
    message = "\n".join(lines)
    print(f"{title}\n{'-' * 40}\n{message}")

    if send_to_tv(title, message):
        print("OK: Sent to TV")
    else:
        print("WARN: Failed to send to TV", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
