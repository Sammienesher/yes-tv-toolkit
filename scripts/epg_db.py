#!/usr/bin/env python3
"""
Index EPG XMLTV into SQLite for fast queries.
Run daily after EPG download to create/refresh the database.
Designed to be run as a script or imported as a module.
"""
import sqlite3
import xml.etree.ElementTree as ET
import os, sys, json, re
from datetime import datetime, timezone, timedelta

DB_PATH = os.path.expanduser("~/.hermes/data/epg/epg.db")
XML_PATH = os.path.expanduser("~/.hermes/data/epg/epg-il.xml")
YES_CHANNELS_PATH = os.path.expanduser("~/.hermes/data/yes_channels.json")
IL_TZ = timezone(timedelta(hours=3))

def parse_xmltv_time(t):
    """Parse XMLTV time format YYYYMMDDHHMMSS ZZZZ to datetime."""
    t = t.strip()
    dt_str = t[:14]
    try:
        dt = datetime.strptime(dt_str, "%Y%m%d%H%M%S")
        if len(t) > 14:
            tz_part = t[14:].strip()
            if tz_part.startswith("+"):
                hours = int(tz_part[1:3])
                mins = int(tz_part[3:5]) if len(tz_part) >= 5 else 0
                dt = dt - timedelta(hours=hours, minutes=mins)
        return dt.replace(tzinfo=timezone.utc)
    except:
        return None

def index_epg():
    """Parse EPG XML and index into SQLite."""
    if not os.path.exists(XML_PATH):
        print(f"EPG XML not found: {XML_PATH}")
        return False

    tree = ET.parse(XML_PATH)
    root = tree.getroot()

    # Load yes channel mapping for number→name lookups
    ch_num_to_name = {}
    if os.path.exists(YES_CHANNELS_PATH):
        with open(YES_CHANNELS_PATH) as f:
            ch_num_to_name = json.load(f)
    # Build reverse: EPG display name → yes channel number
    epg_id_to_number = {}
    epg_id_to_display = {}
    for ch in root.findall(".//channel"):
        cid = ch.get("id")
        dn = ch.find("display-name")
        if dn is not None and cid:
            dn_text = dn.text
            epg_id_to_display[cid] = dn_text
            # Normalize EPG name: strip "IL - " prefix for matching
            epg_name_clean = dn_text.replace("IL - ", "").strip()
            # Try to find matching yes channel number
            for num, name in ch_num_to_name.items():
                if name == epg_name_clean or epg_name_clean in name or name in epg_name_clean:
                    epg_id_to_number[cid] = num
                    break

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # Recreate tables (daily rotation)
    cur.executescript("""
        DROP TABLE IF EXISTS programmes;
        DROP TABLE IF EXISTS channels;
        
        CREATE TABLE channels (
            epg_id TEXT PRIMARY KEY,
            display_name TEXT,
            yes_number TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        );
        
        CREATE TABLE programmes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_epg_id TEXT,
            title TEXT,
            description TEXT,
            start_utc TEXT,
            stop_utc TEXT,
            category TEXT,
            FOREIGN KEY (channel_epg_id) REFERENCES channels(epg_id)
        );
        
        CREATE INDEX idx_prog_channel ON programmes(channel_epg_id);
        CREATE INDEX idx_prog_start ON programmes(start_utc);
        CREATE INDEX idx_prog_channel_start ON programmes(channel_epg_id, start_utc);
    """)

    # Insert channels
    for cid, display in epg_id_to_display.items():
        cur.execute(
            "INSERT OR REPLACE INTO channels (epg_id, display_name, yes_number) VALUES (?, ?, ?)",
            (cid, display, epg_id_to_number.get(cid))
        )

    # Insert programmes
    count = 0
    for prog in root.findall(".//programme"):
        cid = prog.get("channel")
        if cid not in epg_id_to_display:
            continue
        title_el = prog.find("title")
        desc_el = prog.find("desc")
        cat_el = prog.find("category")
        start_dt = parse_xmltv_time(prog.get("start", ""))
        stop_dt = parse_xmltv_time(prog.get("stop", ""))
        if not start_dt or not stop_dt:
            continue
        cur.execute(
            "INSERT INTO programmes (channel_epg_id, title, description, start_utc, stop_utc, category) VALUES (?, ?, ?, ?, ?, ?)",
            (
                cid,
                (title_el.text if title_el is not None else "Unknown").strip(),
                (desc_el.text[:500] if desc_el is not None else "").strip(),
                start_dt.isoformat(),
                stop_dt.isoformat(),
                (cat_el.text if cat_el is not None else "").strip(),
            )
        )
        count += 1

    conn.commit()
    channels_count = len(epg_id_to_display)
    print(f"✅ EPG indexed: {channels_count} channels, {count} programmes")
    conn.close()
    return True

def query_channel(channel_query):
    """
    Query what's on a channel.
    channel_query: channel number (str/int) or channel name.
    Returns list of current/upcoming programmes.
    """
    if not os.path.exists(DB_PATH):
        return None

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    now_utc = datetime.now(timezone.utc).isoformat()

    # Find channel by number or name
    epg_ids = []
    # Try by yes number
    if str(channel_query).isdigit():
        cur.execute("SELECT epg_id FROM channels WHERE yes_number = ?", (str(channel_query),))
        epg_ids = [r[0] for r in cur.fetchall()]

    # Try by name match in display_name
    if not epg_ids:
        cur.execute(
            "SELECT epg_id FROM channels WHERE display_name LIKE ?",
            (f"%{channel_query}%",)
        )
        epg_ids = [r[0] for r in cur.fetchall()]

    if not epg_ids:
        conn.close()
        return None

    results = []
    for eid in epg_ids:
        cur.execute(
            "SELECT display_name, yes_number FROM channels WHERE epg_id = ?",
            (eid,)
        )
        ch_info = cur.fetchone()

        # Now playing
        cur.execute(
            """SELECT title, description, start_utc, stop_utc FROM programmes
               WHERE channel_epg_id = ? AND start_utc <= ? AND stop_utc > ?
               ORDER BY start_utc LIMIT 1""",
            (eid, now_utc, now_utc)
        )
        now_playing = cur.fetchone()

        # Upcoming (next 3 hours)
        later_utc = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
        cur.execute(
            """SELECT title, description, start_utc, stop_utc FROM programmes
               WHERE channel_epg_id = ? AND start_utc > ? AND start_utc < ?
               ORDER BY start_utc LIMIT 5""",
            (eid, now_utc, later_utc)
        )
        upcoming = cur.fetchall()

        results.append({
            "channel": ch_info["display_name"] if ch_info else eid,
            "number": ch_info["yes_number"] if ch_info else None,
            "now_playing": dict(now_playing) if now_playing else None,
            "upcoming": [dict(u) for u in upcoming]
        })

    conn.close()
    return results

def query_time_range(channel_query, start_h, end_h):
    """
    Query what's playing on a channel between start_h and end_h today.
    """
    if not os.path.exists(DB_PATH):
        return None

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Find channel
    epg_ids = []
    if str(channel_query).isdigit():
        cur.execute("SELECT epg_id FROM channels WHERE yes_number = ?", (str(channel_query),))
        epg_ids = [r[0] for r in cur.fetchall()]
    if not epg_ids:
        cur.execute("SELECT epg_id FROM channels WHERE display_name LIKE ?", (f"%{channel_query}%",))
        epg_ids = [r[0] for r in cur.fetchall()]
    if not epg_ids:
        conn.close()
        return None

    today = datetime.now(IL_TZ)
    range_start = today.replace(hour=start_h, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
    range_end = today.replace(hour=end_h, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()

    results = []
    for eid in epg_ids:
        cur.execute("SELECT display_name, yes_number FROM channels WHERE epg_id = ?", (eid,))
        ch_info = cur.fetchone()
        cur.execute(
            """SELECT title, description, start_utc, stop_utc FROM programmes
               WHERE channel_epg_id = ? AND start_utc >= ? AND start_utc < ?
               ORDER BY start_utc""",
            (eid, range_start, range_end)
        )
        progs = cur.fetchall()
        results.append({
            "channel": ch_info["display_name"] if ch_info else eid,
            "number": ch_info["yes_number"] if ch_info else None,
            "programmes": [dict(p) for p in progs]
        })

    conn.close()
    return results

def list_channels():
    """List all indexed channels with yes numbers."""
    if not os.path.exists(DB_PATH):
        return []
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT epg_id, display_name, yes_number FROM channels ORDER BY CAST(yes_number AS INTEGER), display_name")
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "index":
        index_epg()
    elif len(sys.argv) > 1 and sys.argv[1] == "now":
        ch = sys.argv[2] if len(sys.argv) > 2 else None
        if ch:
            results = query_channel(ch)
            if results:
                for r in results:
                    print(f"\n📺 {r['channel']}" + (f" (yes #{r['number']})" if r['number'] else ""))
                    if r['now_playing']:
                        print(f"  🟢 Now: {r['now_playing']['title']}")
                    if r['upcoming']:
                        print(f"  📅 Upcoming:")
                        for p in r['upcoming']:
                            start_t = datetime.fromisoformat(p['start_utc']).astimezone(IL_TZ).strftime("%H:%M")
                            print(f"     {start_t} - {p['title']}")
            else:
                print(f"No results for '{ch}'")
    elif len(sys.argv) > 3 and sys.argv[1] == "range":
        ch = sys.argv[2]
        h1, h2 = int(sys.argv[3]), int(sys.argv[4])
        results = query_time_range(ch, h1, h2)
        if results:
            for r in results:
                print(f"\n📺 {r['channel']} ({r['number']}):")
                for p in r['programmes']:
                    start_t = datetime.fromisoformat(p['start_utc']).astimezone(IL_TZ).strftime("%H:%M")
                    desc = p['description'][:100] if p['description'] else ""
                    print(f"  {start_t} - {p['title']}")
                    if desc:
                        print(f"       {desc}")
        else:
            print(f"No results for '{ch}'")
    elif len(sys.argv) > 1 and sys.argv[1] == "channels":
        for ch in list_channels():
            num = f" (yes #{ch['yes_number']})" if ch['yes_number'] else ""
            print(f"  {ch['display_name']}{num}")
    else:
        print("Usage:")
        print("  epg_db.py index              — Index EPG XML into SQLite")
        print("  epg_db.py now <channel>      — What's on now + upcoming")
        print("  epg_db.py range <ch> <h1> <h2> — What's on between hours")
        print("  epg_db.py channels           — List all channels")
