#!/usr/bin/env python3
"""
Winner League Live Score Fetcher
Fetches real-time score for a specific game and sends to TvOverlay.
"""
import json
import sys
import urllib.request
import urllib.error

TV_IP = "100.110.31.103"
GAME_EXTERNAL_ID = "218"  # ExternalID from basket.co.il for Holon vs Ness Ziona

TEAM_NAMES = {
    "5": "הפועל חולון",
    "9": "עירוני נס ציונה",
}


def fetch_score():
    url = f"https://stats.segevstats.com/realtimestat_heb/get_team_score.php?game_id={GAME_EXTERNAL_ID}"
    req = urllib.request.Request(
        url,
        headers={
            "x-api-key": "segev32",
            "content-type": "application/json",
            "User-Agent": "Mozilla/5.0",
            "cache-control": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return None, str(e)

    if not data or data.get("error") or not data.get("result", {}).get("boxscore"):
        return None, "No data from API"

    box = data["result"]["boxscore"]
    gi = box.get("gameInfo", {})

    home_score = gi.get("homeScore", "0")
    away_score = gi.get("awayScore", "0")
    current_q = gi.get("currentQuarter", 1)
    time_m = gi.get("currentQuarterTime", {}).get("m", 0)
    time_s = gi.get("currentQuarterTime", {}).get("s", 0)
    finished = gi.get("gameFinished", True)
    home_q_scores = gi.get("homeQuarterScores", [])
    away_q_scores = gi.get("awayQuarterScores", [])

    home_team_id = gi.get("homeTeamId", "")
    away_team_id = gi.get("awayTeamId", "")
    home_name = TEAM_NAMES.get(home_team_id, f"קבוצה {home_team_id}")
    away_name = TEAM_NAMES.get(away_team_id, f"קבוצה {away_team_id}")

    # Build q-by-q string
    q_scores = []
    for i in range(len(home_q_scores)):
        hs = int(home_q_scores[i]) if home_q_scores[i] else 0
        av = int(away_q_scores[i]) if i < len(away_q_scores) and away_q_scores[i] else 0
        if hs > 0 or av > 0:
            q_scores.append(f"ר{i+1}: {hs}-{av}")

    q_by_q = " | ".join(q_scores) if q_scores else ""

    if finished:
        status_line = "🏁 סיום!"
    else:
        status_line = f"🔴 רבע {current_q} | {time_m}:{time_s:02d}"

    # Build notification message
    title = "🏀 ליגת Winner — תוצאה חיה"
    msg = f"{home_name} {home_score} – {away_score} {away_name}\n{status_line}"
    if q_by_q:
        msg += f"\n{q_by_q}"

    return {"title": title, "message": msg}, None


def send_to_tv(title, message, duration=6000):
    url = f"http://{TV_IP}:5001/notify"
    payload = json.dumps({"title": title, "message": message, "duration": duration}).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status < 300
    except Exception as e:
        return False


def main():
    result, err = fetch_score()
    if err:
        print(f"ERROR: {err}")
        send_to_tv("🏀 שגיאה", f"לא ניתן לקבל תוצאה חיה: {err}", 4000)
        sys.exit(1)

    print(f"{result['title']}\n{result['message']}")

    ok = send_to_tv(result["title"], result["message"])
    if not ok:
        print("WARN: Failed to send to TV")
        sys.exit(1)

    print("OK: Sent to TV")


if __name__ == "__main__":
    main()
