# SegevStats Live Score API — Winner League (Israeli Basketball)

The only reliable source for **real-time** Winner League scores. The official basket.co.il API only updates after games end (final scores), not during play.

## Overview

- **Base:** `https://stats.segevstats.com/realtimestat_heb/`
- **Auth header:** `x-api-key: segev32`
- **Content-Type:** `application/json`
- **Game ID:** The `ExternalID` field from basket.co.il's `/Games` API — **NOT** the `game_id` field
- **Refreshes:** The frontend polls every 15 seconds; scripts should poll every 60-300s

## Endpoints

### GET /get_team_score.php?game_id=<ExternalID> — Live scores & box scores

**Returns** JSON-RPC with current score, quarter breakdown, player stats.

Key fields in `result.boxscore.gameInfo`:

| Field | Type | Description |
|-------|------|-------------|
| `homeScore` | string | Current home score |
| `awayScore` | string | Current away score |
| `homeQuarterScores` | string[] | Per-quarter scores (e.g. `["34","15","0",...]`) |
| `awayQuarterScores` | string[] | Per-quarter scores |
| `currentQuarter` | int | Current quarter number (1-4, or 5+ for OT) |
| `currentQuarterTime` | object | `{m: int, s: int}` — time remaining in quarter |
| `gameFinished` | bool | True when game is over |
| `homeTeamId` | string | Internal team ID |
| `awayTeamId` | string | Internal team ID |
| `homeTimeOut` | string | Timeouts remaining for home team |
| `awayTimeOut` | string | Timeouts remaining for away team |

**Mapping team IDs to names** (from conversation):
- `"5"` = הפועל חולון (Hapoel Holon)
- `"9"` = עירוני נס ציונה (Ironi Ness Ziona)

**Full example response:**
```json
{
  "jsonrpc": "2.0",
  "id": "42",
  "error": null,
  "result": {
    "boxscore": {
      "gameInfo": {
        "homeScore": "49",
        "awayScore": "56",
        "homeQuarterScores": ["34","15","0","0","0","0","0"],
        "awayQuarterScores": ["28","26","0","0","0","0","0"],
        "currentQuarter": 2,
        "currentQuarterTime": {"m": 2, "s": 39},
        "gameFinished": false,
        "gameId": "218",
        "homeTeamId": "5",
        "awayTeamId": "9"
      },
      "homeTeam": { "players": [...] },
      "awayTeam": { "players": [...] }
    }
  }
}
```

### GET /get_team_action.php?game_id=<ExternalID> — Play-by-play

Returns all game actions (shots, fouls, substitutions) with player info.

Field `result.gameInfo` contains team rosters and basic game info.

## Finding Game IDs

1. Fetch all games from basket.co.il: `GET https://basket.co.il/ws/ws.asmx/Games?game_id=0&board_id=5&board_round=0&team_id=0&team_uid=0&cYear=0`
2. Each game has an `ExternalID` field — this is the segevstats game_id
3. Filter by date (`game_date_txt` = `DD/MM/YYYY`) and team names to find the right game

## Known Teams (Internal IDs)

| ID | Team |
|----|------|
| 5 | הפועל חולון |
| 9 | עירוני נס ציונה |

(More IDs to be discovered as games are tracked.)

## Pitfalls

- **No auth beyond the static API key** — may change in the future
- **Game IDs change per season** — always look up ExternalID fresh from basket.co.il
- **Team IDs are internal to segevstats** — not the same as basket.co.il's team_year_id or TeamUID
- **The API is undocumented** — reverse-engineered from the website's JavaScript. May break if the site updates

## Live Test Confirmation (08/05/2026)

A live test during a Bnei Herzliya vs Ironi Kiryat Ata game (2nd quarter) confirmed:
- **basket.co.il ws.asmx/Games:** Scores were 0-0 during live play (game was correctly listed as in-progress but no score data)
- **segevstats get_team_score.php:** Returned correct live scores (30-31 at time of test), quarter info, and clock

**Lesson:** Never trust basket.co.il scores during a game. Always route live queries through segevstats.
