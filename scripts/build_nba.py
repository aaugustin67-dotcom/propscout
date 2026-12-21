#!/usr/bin/env python3
"""PropScout NBA data builder (free ESPN endpoints, no key).

Same shape as docs/data/nhl/:
  stats.json    season, cols, players, logs, done   (one row per player per game)
  games.json    season, games, upcoming
  injuries.json updated, items
  props.json    updated, lines   (no free NBA prop feed is used; keeps the shape)
  status.json   run log
  trends.json   L5/L10 averages + hit rates (written by recent_form)

Sources (public, no API key):
  https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard
  https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={eventId}
  .../teams, .../teams/{abbr}/schedule?season={endingYear}, .../injuries
site.api.espn.com is tried first; site.web.api.espn.com is the fallback host.

Derived stats per game: Points, 2PT Made = FGM - 3PM, Rebounds, Assists,
PRA = PTS+REB+AST, PR = PTS+REB, PA = PTS+AST. Box scores are cached in stats.json
(`done`), so each run only fetches new final games.
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import free_sources as F
import recent_form as RF

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "data", "nba")
os.makedirs(OUT, exist_ok=True)
NOW = datetime.now(timezone.utc)
# ESPN season year is the year the season ends (2026-27 -> 2027).
SEASON_YEAR = NOW.year + 1 if NOW.month >= 7 else NOW.year
COLS = ["season", "game", "date", "team", "opp", "home", "min", "pts", "fgm", "fga", "tpm", "tpa",
        "ftm", "fta", "reb", "ast", "stl", "blk", "to", "pf", "two_pm", "pra", "pr", "pa"]
NBA_BASE = "/apis/site/v2/sports/basketball/nba"
log = []


def note(src, status, msg=""):
    log.append({"source": src, "status": status, "message": msg, "at": NOW.isoformat()})
    print(f"[nba:{src}] {status} {msg}", file=sys.stderr)


def load(name, default):
    try:
        with open(os.path.join(OUT, name)) as f:
            return json.load(f)
    except Exception:
        return default


def save(name, obj):
    with open(os.path.join(OUT, name), "w") as f:
        json.dump(obj, f, separators=(",", ":"))


def pos_group(abbr):
    a = (abbr or "").upper()
    if a == "C":
        return "C"
    if "G" in a:
        return "G"
    if "F" in a:
        return "F"
    return "F"


def _score_of(competitor):
    s = competitor.get("score")
    if isinstance(s, dict):
        s = s.get("value", s.get("displayValue"))
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None


def parse_event(e):
    """ESPN event (schedule or scoreboard item) -> our compact game row."""
    try:
        c = e["competitions"][0]
        comps = {x.get("homeAway"): x for x in c.get("competitors", [])}
        h, a = comps.get("home"), comps.get("away")
        if not h or not a:
            return None
        st = ((c.get("status") or {}).get("type") or {})
        state = st.get("state") or ("post" if st.get("completed") else "pre")
        ko = (e.get("date") or c.get("date") or "").replace("Z", "+00:00")
        hs = as_ = None
        if state == "post":
            # team schedule events give score as {"value": 103.0}; scoreboard events give a string.
            hs, as_ = _score_of(h), _score_of(a)
        return {
            "id": str(e["id"]), "season": SEASON_YEAR, "date": ko[:10], "ko": ko,
            "home": h["team"]["abbreviation"], "away": a["team"]["abbreviation"],
            "hs": hs, "as": as_,
            "state": "FINAL" if state == "post" and hs is not None else "LIVE" if state == "in" else "FUT",
        }
    except Exception:
        return None


def fetch_teams():
    d = F.espn_json(f"{NBA_BASE}/teams", timeout=30)
    teams = {}
    try:
        for t in d["sports"][0]["leagues"][0]["teams"]:
            tm = t["team"]
            teams[tm["abbreviation"]] = tm.get("displayName") or tm["abbreviation"]
    except Exception as e:
        note("teams", "error", str(e))
    return teams


def team_schedule(abbr):
    try:
        d = F.espn_json(f"{NBA_BASE}/teams/{abbr}/schedule?season={SEASON_YEAR}", timeout=30)
        return abbr, d.get("events", [])
    except Exception as e:
        return abbr, {"error": str(e)}


def fetch_scoreboard(day):
    try:
        d = F.espn_json(f"{NBA_BASE}/scoreboard?dates={day.strftime('%Y%m%d')}", timeout=30)
        return d.get("events", [])
    except Exception as e:
        note("scoreboard", "error", str(e))
        return []


def fetch_box(gid):
    try:
        d = F.espn_json(f"{NBA_BASE}/summary?event={gid}", timeout=30)
        bs = d.get("boxscore") or {}
        if not bs.get("players"):
            return gid, None
        st = (((d.get("header") or {}).get("competitions") or [{}])[0].get("status") or {}).get("type") or {}
        if st.get("state") != "post" and not st.get("completed"):
            return gid, None
        return gid, d
    except Exception:
        return gid, None


def fetch_injuries(teams):
    items = []
    try:
        d = F.espn_json(f"{NBA_BASE}/injuries", timeout=30)
        name_to_abbr = {v: k for k, v in teams.items()}
        for t in d.get("injuries", []):
            team = name_to_abbr.get(t.get("displayName"), t.get("displayName"))
            for i in t.get("injuries", []):
                a = i.get("athlete") or {}
                pos = ((a.get("position") or {}).get("abbreviation") or "").upper()
                items.append({
                    "team": team, "name": a.get("displayName"), "pos": pos,
                    "grp": pos_group(pos) if pos else None,
                    "status": i.get("status"), "detail": (i.get("shortComment") or "")[:220],
                    "date": i.get("date"), "pid": str(a.get("id")) if a.get("id") else None,
                })
        note("injuries", "ok", f"{len(items)} entries")
    except Exception as e:
        note("injuries", "error", str(e))
        items = load("injuries.json", {"items": []}).get("items", [])
    return {"updated": NOW.isoformat(), "items": items}


def main():
    # ---- teams + schedules -> every game of the current season ----
    teams = fetch_teams()
    games = {}
    if teams:
        with ThreadPoolExecutor(8) as ex:
            results = list(ex.map(team_schedule, sorted(teams)))
        errs = 0
        for abbr, evs in results:
            if isinstance(evs, dict):
                errs += 1
                continue
            for e in evs:
                g = parse_event(e)
                if g:
                    games[g["id"]] = g
        note("schedule", "ok" if not errs else "warn", f"{len(games)} games known, {errs} team schedules failed")
    # Today's scoreboard keeps the slate's live/final state fresh.
    from zoneinfo import ZoneInfo
    et_today = NOW.astimezone(ZoneInfo("America/New_York")).date()
    for ev in fetch_scoreboard(et_today):
        g = parse_event(ev)
        if g and g["id"] in games:
            games[g["id"]].update({k: g[k] for k in ("state", "hs", "as", "ko")})
    if not games:
        note("schedule", "error", "no games fetched - keeping previous files")
        return 1

    st_old = load("stats.json", {"season": SEASON_YEAR, "cols": COLS, "players": {}, "logs": {}, "done": []})
    players, logs = st_old.get("players", {}), st_old.get("logs", {})
    done = set(str(x) for x in st_old.get("done", []))
    todo = [gid for gid, g in games.items() if g["hs"] is not None and gid not in done]

    # ---- box scores: only new final games ----
    fetched = 0
    with ThreadPoolExecutor(12) as ex:
        for gid, d in ex.map(fetch_box, todo):
            if not d:
                continue
            g = games[gid]
            for tm in (d.get("boxscore") or {}).get("players", []):
                team = ((tm.get("team") or {}).get("abbreviation") or "").upper()
                if not team:
                    continue
                opp = g["away"] if team == g["home"] else g["home"]
                home = 1 if team == g["home"] else 0
                for stt in tm.get("statistics", []):
                    names = stt.get("names") or []
                    if "PTS" not in names:
                        continue
                    ix = {n: i for i, n in enumerate(names)}
                    for a in stt.get("athletes", []):
                        if a.get("didNotPlay") or not a.get("stats"):
                            continue
                        vals = a["stats"]
                        ath = a.get("athlete") or {}
                        pid = str(ath.get("id") or "")
                        if not pid:
                            continue

                        def col(name):
                            i = ix.get(name)
                            return vals[i] if i is not None and i < len(vals) else ""

                        fgm, fga = F.to_num(col("FG")), 0
                        fg_s = str(col("FG"))
                        if "-" in fg_s:
                            fgm, fga = (int(float(x)) for x in fg_s.split("-", 1))
                        tpm, tpa = F.to_num(col("3PT")), 0
                        tp_s = str(col("3PT"))
                        if "-" in tp_s:
                            tpm, tpa = (int(float(x)) for x in tp_s.split("-", 1))
                        ftm, fta = F.to_num(col("FT")), 0
                        ft_s = str(col("FT"))
                        if "-" in ft_s:
                            ftm, fta = (int(float(x)) for x in ft_s.split("-", 1))
                        mins = F.to_num(col("MIN"), 0)
                        pts = int(F.to_num(col("PTS"), 0))
                        reb = int(F.to_num(col("REB"), 0))
                        ast = int(F.to_num(col("AST"), 0))
                        two_pm = max(0, fgm - tpm)
                        row = [g["season"], int(gid) if gid.isdigit() else gid, g["date"], team, opp, home,
                               mins, pts, fgm, fga, tpm, tpa, ftm, fta, reb, ast,
                               int(F.to_num(col("STL"), 0)), int(F.to_num(col("BLK"), 0)),
                               int(F.to_num(col("TO"), 0)), int(F.to_num(col("PF"), 0)),
                               two_pm, pts + reb + ast, pts + reb, pts + ast]
                        pl = players.setdefault(pid, {
                            "id": pid, "name": ath.get("displayName") or "", "pos": pos_group((ath.get("position") or {}).get("abbreviation")),
                            "team": team, "img": "", "last": [0, ""], "roster": 1})
                        pl["name"] = ath.get("displayName") or pl.get("name")
                        pl["pos"] = pos_group((ath.get("position") or {}).get("abbreviation")) or pl.get("pos") or "F"
                        pl["team"] = team
                        pl["roster"] = 1
                        pimg = (ath.get("headshot") or {}).get("href") or ""
                        if pimg:
                            pl["img"] = pimg
                        if [g["season"], g["date"]] >= list(pl.get("last") or [0, ""]):
                            pl["last"] = [g["season"], g["date"]]
                        logs.setdefault(pid, []).append(row)
            done.add(gid)
            fetched += 1
    for pid in logs:
        logs[pid].sort(key=lambda r: (r[0], r[2], r[1]))
    # keep only players with game rows
    players = {pid: p for pid, p in players.items() if pid in logs}
    in_players = {p.get("id") for p in players.values()}
    note("boxscores", "ok", f"{fetched} new final games fetched, {len(done)} cached")

    stats_obj = {
        "season": SEASON_YEAR, "cols": COLS, "players": players, "logs": logs,
        "done": sorted(done),
    }
    upcoming = sorted(
        [g for g in games.values() if g["hs"] is None and g["state"] != "FINAL" and
         NOW - timedelta(hours=4) <= datetime.fromisoformat(g["ko"]) <= NOW + timedelta(hours=40)],
        key=lambda g: g["ko"])
    save("stats.json", stats_obj)
    save("games.json", {"season": SEASON_YEAR, "games": sorted(games.values(), key=lambda g: g["ko"]), "upcoming": upcoming})
    save("injuries.json", fetch_injuries(teams))
    props = load("props.json", {"updated": None, "lines": []})
    props["lines"] = [l for l in props.get("lines", []) if l.get("commence")]
    save("props.json", props)
    trends = RF.save_trends("NBA", stats_obj)
    note("trends", "ok", f"{len(trends['players'])} players")
    save("status.json", {
        "updated": NOW.isoformat(), "season": SEASON_YEAR, "seasonLabel": f"{SEASON_YEAR - 1}-{str(SEASON_YEAR)[2:]}",
        "log": log, "ok": True, "players": len(players), "rows": sum(len(v) for v in logs.values()),
        "upcoming": len(upcoming), "games": len(games),
        "sources": {
            "scoreboard": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
            "summary": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={eventId}",
        },
    })
    print(f"[nba] done: {len(players)} players, {sum(len(v) for v in logs.values())} game rows, {len(upcoming)} upcoming", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
