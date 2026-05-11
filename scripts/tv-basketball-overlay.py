#!/usr/bin/env python3
"""
TV Basketball Overlay Data Script
Fetches NBA and Winner League (Israeli) basketball data for TV overlay display.
"""

import urllib.request
import urllib.error
import urllib.parse
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser

# Israel timezone offset (UTC+3, IDT/AST)
ISRAEL_TZ = timezone(timedelta(hours=3))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}
TIMEOUT = 15


def fetch_url(url, extra_headers=None):
    """Fetch URL with error handling. Returns (content_str, error_str)."""
    req = urllib.request.Request(url, headers=HEADERS)
    if extra_headers:
        for k, v in extra_headers.items():
            req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
            # Try UTF-8 first, fallback to latin-1
            try:
                return raw.decode("utf-8"), None
            except UnicodeDecodeError:
                return raw.decode("latin-1"), None
    except urllib.error.HTTPError as e:
        return None, f"HTTP {e.code}: {e.reason}"
    except urllib.error.URLError as e:
        return None, f"URLError: {e.reason}"
    except TimeoutError:
        return None, "Timeout after 15s"
    except Exception as e:
        return None, f"Error: {e}"


# ---------------------------------------------------------------------------
# HTML Parser for Basketball Reference
# ---------------------------------------------------------------------------

class BBRefParser(HTMLParser):
    """Parses basketball-reference.com/boxscores/ page."""

    def __init__(self):
        super().__init__()
        self.games = []
        # State tracking
        self._in_game_summary = False
        self._game_summary_depth = 0
        self._depth = 0

        self._current_game = None
        self._in_teams_table = False
        self._teams_table_depth = 0
        self._current_row_type = None  # 'winner' or 'loser' or None
        self._in_score_td = False
        self._in_team_link = False
        self._score_td_class = None

        self._in_date_row = False
        self._capturing_status = False

        # Per-row tracking (single teams table, row 1=away, row 2=home)
        self._teams_row_num = 0
        self._current_team_name = None
        self._current_score = None
        self._last_tr_class = None
        self._in_right_td = False
        self._in_gamelink_td = False

        # Series info
        self._in_series_div = False

    def handle_starttag(self, tag, attrs):
        self._depth += 1
        attr_dict = dict(attrs)
        classes = attr_dict.get("class", "").split()

        if tag == "div" and "game_summary" in classes:
            self._in_game_summary = True
            self._game_summary_depth = self._depth
            self._current_game = {
                "away_team": "", "home_team": "",
                "away_score": "", "home_score": "",
                "status": "Scheduled", "period": "", "time_remaining": "",
                "series": ""
            }
            self._tables_seen = 0

        if not self._in_game_summary or self._current_game is None:
            return

        # Series info div
        if tag == "div" and "series" in classes:
            self._in_series_div = True

        # Teams table
        if tag == "table" and "teams" in classes:
            self._in_teams_table = True
            self._teams_table_depth = self._depth
            self._tables_seen += 1
            self._current_team_name = None
            self._current_score = None

        if self._in_teams_table:
            if tag == "tr":
                self._last_tr_class = attr_dict.get("class", "")
                self._current_row_type = None
                if "winner" in self._last_tr_class.split():
                    self._current_row_type = "winner"
                elif "loser" in self._last_tr_class.split():
                    self._current_row_type = "loser"
                self._in_right_td = False
                self._in_gamelink_td = False
                self._teams_row_num += 1

            if tag == "td":
                td_class = attr_dict.get("class", "")
                td_classes = td_class.split()
                if "gamelink" in td_classes:
                    self._in_gamelink_td = True
                    self._in_right_td = False
                elif "right" in td_classes:
                    self._in_right_td = True
                    self._in_gamelink_td = False
                else:
                    self._in_right_td = False
                    self._in_gamelink_td = False

            if tag == "a" and not self._in_right_td and not self._in_gamelink_td:
                # Team name link
                self._in_team_link = True

    def handle_endtag(self, tag):
        if tag == "a":
            self._in_team_link = False
        if tag == "td":
            self._in_right_td = False
            self._in_gamelink_td = False
            self._capturing_status = False
        if tag == "tr":
            self._in_date_row = False

        if self._in_teams_table and tag == "table":
            if self._depth <= self._teams_table_depth:
                self._in_teams_table = False
                self._in_right_td = False
                self._in_gamelink_td = False

        if tag == "div" and self._in_series_div:
            self._in_series_div = False

        if self._in_game_summary and tag == "div":
            if self._depth <= self._game_summary_depth:
                self._in_game_summary = False
                if self._current_game and (
                    self._current_game["away_team"] or self._current_game["home_team"]
                ):
                    self.games.append(self._current_game)
                self._current_game = None

        self._depth -= 1

    def handle_data(self, data):
        data = data.strip()
        if not data:
            return

        if not self._in_game_summary or self._current_game is None:
            return

        # Series info
        if self._in_series_div and data:
            if self._current_game["series"] == "":
                self._current_game["series"] = data

        # Team name
        if self._in_teams_table and self._in_team_link:
            if self._teams_row_num == 1:
                self._current_game["away_team"] = data
            elif self._teams_row_num == 2:
                self._current_game["home_team"] = data

        # Score: right td that is NOT gamelink and contains only digits
        if self._in_teams_table and self._in_right_td and not self._in_gamelink_td and re.match(r"^\d+$", data):
            if self._teams_row_num == 1 and not self._current_game["away_score"]:
                self._current_game["away_score"] = data
            elif self._teams_row_num == 2 and not self._current_game["home_score"]:
                self._current_game["home_score"] = data

        # Status parsing from gamelink td (row 1 only)
        if self._in_teams_table and self._in_gamelink_td and self._teams_row_num == 1:
            self._parse_status(data)

    def _parse_status(self, text):
        g = self._current_game
        if not g:
            return

        text = text.strip()
        if not text:
            return

        text_lower = text.lower()

        # Final (also handle bare "F" text node before span)
        if text_lower == "f" or "final" in text_lower:
            g["status"] = "Final"
            if "ot" in text_lower:
                g["period"] = "OT"
            return

        # Halftime
        if "halftime" in text_lower or "half" in text_lower:
            g["status"] = "In Progress"
            g["period"] = "HT"
            g["time_remaining"] = "Halftime"
            return

        # Postponed / Cancelled
        if "postponed" in text_lower:
            g["status"] = "Postponed"
            return
        if "cancelled" in text_lower or "canceled" in text_lower:
            g["status"] = "Cancelled"
            return

        # Quarter patterns: "Q1 5:00", "1st Q 5:00", "2nd 3:00"
        qmatch = re.search(r"(Q(\d)|(\d)(st|nd|rd|th)\s*Q?|OT)\s*([\d:]+)?", text, re.IGNORECASE)
        if qmatch:
            g["status"] = "In Progress"
            full = qmatch.group(1)
            if "OT" in full.upper():
                g["period"] = "OT"
            elif qmatch.group(2):
                g["period"] = f"Q{qmatch.group(2)}"
            elif qmatch.group(3):
                g["period"] = f"Q{qmatch.group(3)}"
            if qmatch.group(5):
                g["time_remaining"] = qmatch.group(5)
            return

        # Scheduled time: "7:30 pm ET", "7:00 ET"
        time_match = re.search(r"(\d{1,2}:\d{2})\s*(am|pm)?\s*(ET|EST|EDT)?", text, re.IGNORECASE)
        if time_match:
            g["status"] = "Scheduled"
            raw_time = time_match.group(1)
            ampm = time_match.group(2) or ""
            # Convert ET to Israel time
            try:
                fmt = "%I:%M %p" if ampm else "%H:%M"
                t_str = f"{raw_time} {ampm}".strip()
                now_il = datetime.now(ISRAEL_TZ)
                parsed = datetime.strptime(t_str, fmt)
                # ET = UTC-5 (EST) or UTC-4 (EDT); use UTC-4 during NBA season (Apr-Jun playoff)
                et_offset = -4
                naive_et = now_il.replace(
                    hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0,
                    tzinfo=None
                )
                et_tz = timezone(timedelta(hours=et_offset))
                dt_et = naive_et.replace(tzinfo=et_tz)
                dt_il = dt_et.astimezone(ISRAEL_TZ)
                g["time_remaining"] = dt_il.strftime("%H:%M")
            except Exception:
                g["time_remaining"] = raw_time
            return


def parse_bbref_html(html):
    """Parse basketball-reference HTML and return list of game dicts."""
    parser = BBRefParser()
    try:
        parser.feed(html)
    except Exception as e:
        return [], f"Parse error: {e}"
    return parser.games, None


# ---------------------------------------------------------------------------
# Alternate: regex-based fallback for BBRef
# ---------------------------------------------------------------------------

def parse_bbref_regex(html):
    """
    Regex-based fallback parser for BBRef boxscores page.
    Extracts game summaries as raw text blocks and parses them.
    """
    games = []
    # Find all game_summary divs
    pattern = re.compile(
        r'<div[^>]+class="[^"]*game_summary[^"]*"[^>]*>(.*?)</div>\s*</div>\s*</div>',
        re.DOTALL
    )
    for m in pattern.finditer(html):
        block = m.group(1)
        game = _parse_game_block(block)
        if game:
            games.append(game)
    return games


def _parse_game_block(block):
    """Parse a single game_summary block."""
    game = {
        "away_team": "", "home_team": "",
        "away_score": "", "home_score": "",
        "status": "Scheduled", "period": "", "time_remaining": "",
        "series": ""
    }

    # Find the single <table class="teams"> block
    teams_table_match = re.search(
        r'<table[^>]+class="[^"]*teams[^"]*"[^>]*>(.*?)</table>', block, re.DOTALL
    )
    if not teams_table_match:
        return None

    table_content = teams_table_match.group(1)

    # Extract the 2 <tr> rows
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table_content, re.DOTALL)
    for i, row in enumerate(rows[:2]):
        # Team name: first <a> in first <td>
        name_match = re.search(r'<td[^>]*>.*?<a[^>]+>([^<]+)</a>', row, re.DOTALL)
        if name_match:
            name = name_match.group(1).strip()
            if i == 0:
                game["away_team"] = name
            else:
                game["home_team"] = name

        # Score: <td class="right"> containing only digits (NOT gamelink)
        for td_match in re.finditer(r'<td([^>]*)>([^<]*)</td>', row):
            td_attrs = td_match.group(1)
            td_content = td_match.group(2).strip()
            td_classes = re.search(r'class="([^"]*)"', td_attrs)
            td_class_str = td_classes.group(1) if td_classes else ""
            if "right" in td_class_str.split() and "gamelink" not in td_class_str.split():
                if re.match(r'^\d+$', td_content):
                    if i == 0 and not game["away_score"]:
                        game["away_score"] = td_content
                    elif i == 1 and not game["home_score"]:
                        game["home_score"] = td_content

        # Status from gamelink td in row 1 only
        if i == 0:
            gamelink_match = re.search(r'<td[^>]+class="[^"]*gamelink[^"]*"[^>]*>(.*?)</td>', row, re.DOTALL)
            if gamelink_match:
                status_text = re.sub(r'<[^>]+>', '', gamelink_match.group(1)).strip()
                _apply_status(game, status_text)

    if not game["away_team"] and not game["home_team"]:
        return None

    # Series info
    series_match = re.search(r'<div[^>]+class="[^"]*series[^"]*"[^>]*>(.*?)</div>', block, re.DOTALL)
    if series_match:
        series_text = re.sub(r'<[^>]+>', '', series_match.group(1)).strip()
        game["series"] = series_text

    return game


def _apply_status(game, text):
    """Apply status parsing logic to a game dict."""
    text_lower = text.lower()

    if "final" in text_lower:
        game["status"] = "Final"
        if "ot" in text_lower:
            game["period"] = "OT"
        return

    if "halftime" in text_lower or "half time" in text_lower:
        game["status"] = "In Progress"
        game["period"] = "HT"
        game["time_remaining"] = "Halftime"
        return

    if "postponed" in text_lower:
        game["status"] = "Postponed"
        return

    if "cancelled" in text_lower or "canceled" in text_lower:
        game["status"] = "Cancelled"
        return

    qmatch = re.search(
        r"(Q(\d)|(\d)(?:st|nd|rd|th)\s*Q?|OT)\s*([\d:]+)?",
        text, re.IGNORECASE
    )
    if qmatch:
        game["status"] = "In Progress"
        if "OT" in qmatch.group(1).upper():
            game["period"] = "OT"
        elif qmatch.group(2):
            game["period"] = f"Q{qmatch.group(2)}"
        elif qmatch.group(3):
            game["period"] = f"Q{qmatch.group(3)}"
        if qmatch.group(4):
            game["time_remaining"] = qmatch.group(4)
        return

    time_match = re.search(r"(\d{1,2}:\d{2})\s*(am|pm)?\s*(?:ET|EST|EDT)?", text, re.IGNORECASE)
    if time_match:
        game["status"] = "Scheduled"
        raw_time = time_match.group(1)
        ampm = (time_match.group(2) or "").strip()
        try:
            fmt = "%I:%M %p" if ampm else "%H:%M"
            t_str = f"{raw_time} {ampm}".strip() if ampm else raw_time
            parsed = datetime.strptime(t_str, fmt)
            now_il = datetime.now(ISRAEL_TZ)
            et_tz = timezone(timedelta(hours=-4))
            dt_et = now_il.replace(
                hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0,
                tzinfo=et_tz
            )
            dt_il = dt_et.astimezone(ISRAEL_TZ)
            game["time_remaining"] = dt_il.strftime("%H:%M")
        except Exception:
            game["time_remaining"] = raw_time


# ---------------------------------------------------------------------------
# NBA Fetcher
# ---------------------------------------------------------------------------

def fetch_nba_games():
    """Fetch NBA games from basketball-reference.com. Returns list of game dicts."""
    url = "https://www.basketball-reference.com/boxscores/"
    html, err = fetch_url(url)

    if err:
        return None, f"API_ERROR: {err}"
    if not html:
        return None, "EMPTY_RESPONSE"

    # Try HTML parser first
    games, parse_err = parse_bbref_html(html)

    # Fallback to regex parser if HTML parser found nothing
    if not games:
        games = parse_bbref_regex(html)

    # Filter to today's games
    today_il = datetime.now(ISRAEL_TZ)
    today_et = today_il.astimezone(timezone(timedelta(hours=-4)))
    # BBRef shows today's games on the boxscores page by default
    # All games on this page are for today's date in ET

    return games, None


# ---------------------------------------------------------------------------
# Winner League Fetcher
# ---------------------------------------------------------------------------

WINNER_API_BASE = "https://basket.co.il/ws/ws.asmx"

TEAM_NAME_MAP = {
    # Common cleanups / known teams
    "מכבי": "מכבי",
    "הפועל": "הפועל",
}


def fetch_winner_games():
    """Fetch Winner League games. Returns list of game dicts."""
    url = (
        f"{WINNER_API_BASE}/Games"
        "?game_id=0&board_id=5&board_round=0"
        "&team_id=0&team_uid=0&cYear=0"
    )

    content, err = fetch_url(
        url,
        extra_headers={"Accept": "application/json, text/javascript, */*"}
    )

    if err:
        return None, f"API_ERROR: {err}"
    if not content:
        return None, "EMPTY_RESPONSE"

    # Try JSON parse
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        # Try extracting JSON from possible wrapper
        json_match = re.search(r'\{.*\}', content, re.DOTALL)
        if json_match:
            try:
                data = json.loads(json_match.group(0))
            except Exception:
                return None, "API_ERROR: Invalid JSON response"
        else:
            return None, "API_ERROR: No JSON in response"

    # Navigate to games list
    games_raw = []
    if isinstance(data, dict):
        for key in ("games", "Games", "data", "result"):
            if key in data:
                games_raw = data[key]
                break
        if not games_raw and "d" in data:
            inner = data["d"]
            if isinstance(inner, str):
                try:
                    inner = json.loads(inner)
                except Exception:
                    pass
            if isinstance(inner, dict):
                for key in ("games", "Games", "data"):
                    if key in inner:
                        games_raw = inner[key]
                        break
            elif isinstance(inner, list):
                games_raw = inner
    elif isinstance(data, list):
        games_raw = data

    if not games_raw:
        return [], None

    # Filter to today's games (or upcoming)
    today_il = datetime.now(ISRAEL_TZ)
    today_str = today_il.strftime("%d/%m/%Y")

    processed = []
    for g in games_raw:
        if not isinstance(g, dict):
            continue

        game_date = g.get("game_date_txt", g.get("GameDate", ""))
        team1 = g.get("team1_name", g.get("Team1Name", ""))
        team2 = g.get("team2_name", g.get("Team2Name", ""))
        score1 = str(g.get("score_team1", g.get("ScoreTeam1", "")))
        score2 = str(g.get("score_team2", g.get("ScoreTeam2", "")))
        board_name = g.get("board_name", g.get("BoardName", "ליגת Winner סל"))
        game_number = str(g.get("gameNumber", g.get("GameNumber", "")))
        time_of_game = g.get("TimeOfGame", g.get("GameTime", ""))
        place = g.get("PlaceOfGameHeb", g.get("PlaceOfGame", ""))

        # Determine status
        status = "Scheduled"
        if score1 and score2 and score1 != "0" and score2 != "0":
            # Could be final or in progress — BBRef doesn't give us live data here
            status = "Final"
        elif score1 == "" and score2 == "":
            status = "Scheduled"

        processed.append({
            "team1": team1,
            "team2": team2,
            "score1": score1,
            "score2": score2,
            "status": status,
            "round": game_number,
            "date": game_date,
            "time": time_of_game,
            "place": place,
            "board": board_name,
        })

    # Sort: today first, then by time
    def sort_key(g):
        is_today = 1 if g["date"] == today_str else 0
        return (-is_today, g["date"], g["time"])

    processed.sort(key=sort_key)

    # Filter to today only (or all if none today)
    today_games = [g for g in processed if g["date"] == today_str]
    if today_games:
        return today_games, None

    # If no today games, return upcoming (next 7 days)
    upcoming = []
    for g in processed:
        try:
            gdate = datetime.strptime(g["date"], "%d/%m/%Y").replace(tzinfo=ISRAEL_TZ)
            if gdate >= today_il and (gdate - today_il).days <= 7:
                upcoming.append(g)
        except Exception:
            pass
    return upcoming[:10], None


# ---------------------------------------------------------------------------
# BEST section: pick most interesting games
# ---------------------------------------------------------------------------

RIVALRY_PAIRS = [
    ("Lakers", "Celtics"), ("Lakers", "Warriors"), ("Celtics", "Heat"),
    ("Warriors", "Cavaliers"), ("Bulls", "Pistons"), ("Knicks", "Pacers"),
    ("Thunder", "Nuggets"), ("76ers", "Knicks"), ("Heat", "Knicks"),
]

HEBREW_TEAMS = {
    "Lakers": "לייקרס",
    "Celtics": "סלטיקס",
    "Warriors": "ווריורס",
    "Heat": "הית",
    "Bulls": "בולס",
    "Knicks": "ניקס",
    "Nets": "נטס",
    "Bucks": "באקס",
    "76ers": "סיקסרס",
    "Nuggets": "נאגטס",
    "Thunder": "תאנדר",
    "Suns": "סאנס",
    "Clippers": "קליפרס",
    "Mavericks": "מאבריקס",
    "Spurs": "ספארס",
    "Rockets": "רוקטס",
    "Grizzlies": "גריזליז",
    "Pelicans": "פליקנס",
    "Jazz": "ג'אז",
    "Kings": "קינגס",
    "Trail Blazers": "בלייזרס",
    "Timberwolves": "טימברוולבס",
    "Pacers": "פייסרס",
    "Cavaliers": "קאבס",
    "Pistons": "פיסטונס",
    "Raptors": "ראפטורס",
    "Magic": "מאג'יק",
    "Hawks": "הוקס",
    "Hornets": "הורנטס",
    "Wizards": "ויזארדס",
}


def team_to_hebrew(name):
    """Convert team name to Hebrew shorthand."""
    for eng, heb in HEBREW_TEAMS.items():
        if eng.lower() in name.lower():
            return heb
    return name


def is_close_game(away_score, home_score):
    """Check if game score is close (within 10 points)."""
    try:
        a = int(away_score)
        h = int(home_score)
        return abs(a - h) <= 10
    except (ValueError, TypeError):
        return False


def is_rivalry(away, home):
    for t1, t2 in RIVALRY_PAIRS:
        if (t1.lower() in away.lower() or t1.lower() in home.lower()) and \
           (t2.lower() in away.lower() or t2.lower() in home.lower()):
            return True
    return False


def score_game_interest(game):
    """Return interest score for a game (higher = more interesting)."""
    score = 0

    status = game.get("status", "")
    if status == "In Progress":
        score += 5
    elif status == "Final":
        score += 2
    else:
        score += 0

    away = game.get("away_team", "")
    home = game.get("home_team", "")

    if is_rivalry(away, home):
        score += 4

    if is_close_game(game.get("away_score", ""), game.get("home_score", "")):
        score += 3

    # Playoff bonus (series info present)
    if game.get("series"):
        score += 2

    # OT bonus
    if game.get("period") in ("OT", "2OT"):
        score += 2

    return score


def score_winner_interest(game):
    """Score Winner League game interest."""
    score = 0

    t1 = game.get("team1", "")
    t2 = game.get("team2", "")

    # Maccabi Tel Aviv is the crown jewel
    if "מכבי" in t1 and "תל אביב" in t1:
        score += 6
    elif "מכבי" in t1:
        score += 3
    if "מכבי" in t2 and "תל אביב" in t2:
        score += 6
    elif "מכבי" in t2:
        score += 3

    # Hapoel Jerusalem / Hapoel games
    if "הפועל" in t1:
        score += 2
    if "הפועל" in t2:
        score += 2

    if game.get("status") == "Final":
        if is_close_game(game.get("score1", ""), game.get("score2", "")):
            score += 4

    if game.get("status") == "In Progress":
        score += 5

    return score


def build_best_lines(nba_games, winner_games):
    """Build BEST section lines (top 3 most interesting games in Hebrew)."""
    candidates = []

    for g in (nba_games or []):
        s = score_game_interest(g)
        away_h = team_to_hebrew(g.get("away_team", ""))
        home_h = team_to_hebrew(g.get("home_team", ""))
        status = g.get("status", "")
        ascore = g.get("away_score", "")
        hscore = g.get("home_score", "")
        period = g.get("period", "")
        time_rem = g.get("time_remaining", "")

        if status == "Final":
            # Determine winner
            try:
                winner_h = away_h if int(ascore) > int(hscore) else home_h
                text = f"{away_h} {ascore}-{hscore} {home_h} | {winner_h} ניצחו"
            except Exception:
                text = f"{away_h} {ascore}-{hscore} {home_h} | סיים"
        elif status == "In Progress":
            period_txt = period or ""
            time_txt = f" {time_rem}" if time_rem and time_rem != "Halftime" else ""
            text = f"{away_h} {ascore}-{hscore} {home_h} | {period_txt}{time_txt} - משחק חי!"
        elif status == "Scheduled":
            time_txt = time_rem if time_rem else ""
            text = f"{away_h} נגד {home_h} | {time_txt} (שעון ישראל)"
        else:
            text = f"{away_h} נגד {home_h} | {status}"

        candidates.append((s, "NBA", text))

    for g in (winner_games or []):
        s = score_winner_interest(g)
        t1 = g.get("team1", "")
        t2 = g.get("team2", "")
        s1 = g.get("score1", "")
        s2 = g.get("score2", "")
        status = g.get("status", "")
        gtime = g.get("time", "")

        if status == "Final":
            try:
                winner_t = t1 if int(s1) > int(s2) else t2
                text = f"{t1} {s1}-{s2} {t2} | {winner_t} ניצחו"
            except Exception:
                text = f"{t1} {s1}-{s2} {t2} | סיים"
        elif status == "In Progress":
            text = f"{t1} {s1}-{s2} {t2} | משחק חי!"
        elif status == "Scheduled":
            text = f"{t1} נגד {t2} | {gtime}"
        else:
            text = f"{t1} נגד {t2}"

        candidates.append((s, "WINNER", text))

    # Sort by interest score descending, take top 3
    candidates.sort(key=lambda x: x[0], reverse=True)
    top3 = candidates[:3]

    lines = []
    for _, league, text in top3:
        lines.append(f"BEST|{text}")

    return lines


# ---------------------------------------------------------------------------
# Output Formatting
# ---------------------------------------------------------------------------

def format_nba_game(g):
    """Format NBA game as GAME| pipe-delimited line."""
    away = g.get("away_team", "")
    home = g.get("home_team", "")
    ascore = g.get("away_score", "")
    hscore = g.get("home_score", "")
    status = g.get("status", "Scheduled")
    period = g.get("period", "")
    time_rem = g.get("time_remaining", "")

    return f"GAME|{away}|{home}|{ascore}|{hscore}|{status}|{period}|{time_rem}"


def format_winner_game(g):
    """Format Winner League game as GAME| pipe-delimited line."""
    t1 = g.get("team1", "")
    t2 = g.get("team2", "")
    s1 = g.get("score1", "")
    s2 = g.get("score2", "")
    status = g.get("status", "Scheduled")
    rnd = g.get("round", "")
    date = g.get("date", "")
    time = g.get("time", "")
    return f"GAME|{t1}|{t2}|{s1}|{s2}|{status}|{rnd}|{date}|{time}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    # Fetch NBA games
    nba_games, nba_err = fetch_nba_games()
    winner_games, winner_err = fetch_winner_games()

    # === NBA ===
    print("=== NBA ===")
    if nba_err and nba_err.startswith("API_ERROR"):
        print(nba_err)
    elif nba_err:
        print(f"API_ERROR: {nba_err}")
    elif not nba_games:
        print("NO_GAMES")
    else:
        for g in nba_games:
            print(format_nba_game(g))

    # === WINNER ===
    print("=== WINNER ===")
    if winner_err and winner_err.startswith("API_ERROR"):
        print(winner_err)
    elif winner_err:
        print(f"API_ERROR: {winner_err}")
    elif winner_games is None:
        print("EMPTY_RESPONSE")
    elif not winner_games:
        print("NO_GAMES")
    else:
        for g in winner_games:
            print(format_winner_game(g))

    # === BEST ===
    print("=== BEST ===")
    nba_for_best = nba_games if not nba_err else []
    winner_for_best = winner_games if not winner_err else []

    best_lines = build_best_lines(nba_for_best, winner_for_best)
    if best_lines:
        for line in best_lines:
            print(line)
    else:
        print("NO_GAMES")


if __name__ == "__main__":
    main()
