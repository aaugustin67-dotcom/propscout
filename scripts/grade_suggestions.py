#!/usr/bin/env python3
"""Grade PENDING suggestions from final box scores (free sources, no key).

Runs at 6:00 AM EST (11:00 UTC) from .github/workflows/update-propscout.yml, and also
after the data refresh. Only rows with status PENDING are touched.

  NBA  ESPN summary?event={eventId} box score -> PTS, REB, AST, FG, 3PT
       2PT Made = FGM - 3PM; PRA = PTS+REB+AST; PR = PTS+REB; PA = PTS+AST
  NHL  api-web.nhle.com/v1/gamecenter/{gameId}/boxscore -> SOG, Assists
  NFL  docs/data/stats.json (nflverse weekly) -> passing_yards / receiving_yards;
       falls back to the nflverse stats_player_week CSV when the local build has not
       picked up the game yet.

Sets status (HIT / MISS / PUSH / VOID), actualValue and gradedAt, then rewrites
docs/data/suggestions_log.json. A player who did not play is VOID. When a game is
not final yet the row stays PENDING; after 96 hours without a final box score it is VOID.
"""
import argparse
import csv
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C
import free_sources as F
import slate_model as M

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "docs", "data")
LOG_PATH = os.path.join(DATA, "suggestions_log.json")
NBA_BASE = "/apis/site/v2/sports/basketball/nba"
NFLVERSE_WEEKLY = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{season}.csv"
VOID_AFTER_H = 96


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def save(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, separators=(",", ":"))


def cached(cache, key, fn):
    if key not in cache:
        try:
            cache[key] = ("ok", fn())
        except Exception as e:  # noqa: BLE001
            cache[key] = ("err", str(e))
    return cache[key]


def pair(v):
    s = str(v or "")
    if "-" in s:
        a, b = s.split("-", 1)
        return int(F.to_num(a, 0)), int(F.to_num(b, 0))
    return int(F.to_num(s, 0)), 0


# ---------------- NBA ----------------
def nba_summary(eid, cache):
    state, payload = cached(cache, ("nba", str(eid)),
                            lambda: F.espn_json(f"{NBA_BASE}/summary?event={eid}", timeout=30))
    return state, payload


def nba_value(pick, cache):
    """-> (state, value, msg) with state in final | void | pending."""
    eid = pick.get("eventId")
    if not eid:
        return "pending", None, "no eventId"
    state, d = nba_summary(eid, cache)
    if state != "ok":
        return "pending", None, f"espn error: {d}"
    st = (((d.get("header") or {}).get("competitions") or [{}])[0].get("status") or {}).get("type") or {}
    if st.get("state") != "post" and not st.get("completed"):
        return "pending", None, "game not final"
    bs = d.get("boxscore") or {}
    pid = str(pick.get("playerId") or "")
    nn = F.norm(pick.get("player"))
    found = None
    for tm in bs.get("players") or []:
        for stt in tm.get("statistics") or []:
            names = stt.get("names") or []
            if "PTS" not in names:
                continue
            ix = {n: i for i, n in enumerate(names)}
            for a in stt.get("athletes") or []:
                ath = a.get("athlete") or {}
                if str(ath.get("id") or "") != pid and F.norm(ath.get("displayName")) != nn:
                    continue
                found = (a, ix)
                break
            if found:
                break
        if found:
            break
    if not found:
        return "void", None, "player not in box score"
    a, ix = found
    if a.get("didNotPlay") or not a.get("stats"):
        return "void", None, "did not play"
    vals = a["stats"]

    def col(n):
        i = ix.get(n)
        return vals[i] if i is not None and i < len(vals) else ""

    pts = int(F.to_num(col("PTS"), 0))
    reb = int(F.to_num(col("REB"), 0))
    ast = int(F.to_num(col("AST"), 0))
    fgm, _ = pair(col("FG"))
    tpm, _ = pair(col("3PT"))
    mk = (pick.get("marketKey") or "").lower()
    if mk == "points":
        v = pts
    elif mk == "two_pm":
        v = max(0, fgm - tpm)
    elif mk == "pra":
        v = pts + reb + ast
    elif mk == "pr":
        v = pts + reb
    elif mk == "pa":
        v = pts + ast
    else:
        return "pending", None, f"unknown NBA market {mk}"
    return "final", v, ""


# ---------------- NHL ----------------
def nhl_value(pick, cache):
    gid = pick.get("eventId")
    if not gid:
        return "pending", None, "no eventId"
    state, d = cached(cache, ("nhl", str(gid)), lambda: F.nhl_json(f"/gamecenter/{gid}/boxscore", timeout=30))
    if state != "ok":
        return "pending", None, f"nhl error: {d}"
    gs = str(d.get("gameState") or "").upper()
    if gs not in ("OFF", "FINAL"):
        return "pending", None, "game not final"
    pid = str(pick.get("playerId") or "")
    nn = F.norm(pick.get("player"))
    pbg = d.get("playerByGameStats") or {}
    found = None
    for side in ("homeTeam", "awayTeam"):
        for grp in ("forwards", "defense", "goalies"):
            for p in (pbg.get(side) or {}).get(grp, []) or []:
                if str(p.get("playerId")) == pid or F.norm((p.get("name") or {}).get("default")) == nn:
                    found = p
                    break
            if found:
                break
        if found:
            break
    if not found:
        return "void", None, "player not in box score"
    mk = (pick.get("marketKey") or "").lower()
    if mk == "sog":
        v = int(F.to_num(found.get("sog"), 0))
    elif mk == "assists":
        v = int(F.to_num(found.get("assists"), 0))
    else:
        return "pending", None, f"unknown NHL market {mk}"
    return "final", v, ""


# ---------------- NFL ----------------
def nfl_value(pick, cache):
    stats = load(os.path.join(DATA, "stats.json"), None)
    games_json = load(os.path.join(DATA, "games.json"), {"games": []})
    pid = str(pick.get("playerId") or "")
    eid = str(pick.get("eventId") or "")
    mk = (pick.get("marketKey") or "").lower()
    stat = C.STAT_KEYS["NFL"].get(mk)
    if not stat:
        return "pending", None, f"unknown NFL market {mk}"
    game = next((g for g in games_json.get("games", []) if str(g.get("id")) == eid), None)
    if game is None and pick.get("team") and pick.get("opponent"):
        game = next((g for g in games_json.get("games", [])
                     if {g.get("home"), g.get("away")} == {pick.get("team"), pick.get("opponent")}
                     and g.get("date") == pick.get("date")), None)
    if stats and stats.get("logs"):
        cols = stats.get("cols") or []
        if "game" in cols and stat in cols:
            gi, si = cols.index("game"), cols.index(stat)
            for r in stats["logs"].get(pid, []):
                if str(r[gi]) == eid:
                    return "final", r[si], ""
    if game is None:
        return "pending", None, "game not found"
    if game.get("hs") is None:
        return "pending", None, "game not final"
    # Local nflverse build has not picked up the game yet -> read the weekly CSV directly.
    season = game.get("season") or pick.get("date", "")[:4]
    state, rows = cached(cache, ("nfl_csv", str(season)),
                         lambda: F.fetch_text(NFLVERSE_WEEKLY.format(season=season), timeout=90, tries=2)[0])
    if state != "ok":
        return "pending", None, "nflverse not ready"
    for row in csv.DictReader(io.StringIO(rows)):
        if str(row.get("game_id")) == eid and str(row.get("player_id") or row.get("gsis_id")) == pid:
            return "final", F.to_num(row.get(stat), 0), ""
    return "void", None, "player not in box score"


# ---------------- grading ----------------
def grade_pick(pick, now, cache):
    """Grade one PENDING row in place. Returns the new status, or None when too early."""
    sport = (pick.get("sport") or "").upper()
    if pick.get("status") != "PENDING":
        return None
    gt = None
    if pick.get("gameTime"):
        try:
            gt = datetime.fromisoformat(str(pick["gameTime"]).replace("Z", "+00:00"))
        except Exception:
            gt = None
    wait = 4.0 if sport == "NFL" else 3.0
    if gt and now < gt + timedelta(hours=wait):
        return None
    if sport == "NBA":
        state, val, msg = nba_value(pick, cache)
    elif sport == "NHL":
        state, val, msg = nhl_value(pick, cache)
    elif sport == "NFL":
        state, val, msg = nfl_value(pick, cache)
    else:
        return None
    if state == "pending" and gt and now > gt + timedelta(hours=VOID_AFTER_H):
        state, val, msg = "void", None, "no final box score after 96h"
    if state == "pending":
        return "PENDING"
    if state == "void":
        pick["status"] = "VOID"
        pick["actualValue"] = None
        pick["gradedAt"] = M.iso_utc(now)
        return "VOID"
    try:
        line = float(pick.get("line"))
        v = float(val)
    except (TypeError, ValueError):
        return "PENDING"
    if v == line:
        status = "PUSH"
    elif (pick.get("direction") or "OVER").upper() == "OVER":
        status = "HIT" if v > line else "MISS"
    else:
        status = "HIT" if v < line else "MISS"
    pick["status"] = status
    pick["actualValue"] = int(v) if v.is_integer() else round(v, 2)
    pick["gradedAt"] = M.iso_utc(now)
    return status


def grade_all(now=None, dry_run=False):
    now = now or M.now_utc()
    log = load(LOG_PATH, {"updated": None, "count": 0, "suggestions": []})
    rows = log.get("suggestions") or []
    cache = {}
    counts = {}
    pending = 0
    for r in rows:
        if (r.get("status") or "PENDING").upper() != "PENDING":
            continue
        try:
            st = grade_pick(r, now, cache)
        except Exception as e:  # noqa: BLE001
            print(f"[grade] {r.get('id')} error: {e}", file=sys.stderr)
            st = "PENDING"
        if not st or st == "PENDING":
            pending += 1
            continue
        counts[st] = counts.get(st, 0) + 1
    graded = sum(counts.values())
    if graded and not dry_run:
        log["updated"] = M.iso_utc(now)
        log["count"] = len(rows)
        save(LOG_PATH, log)
    return counts, pending, len(rows), dry_run


def main(argv=None):
    ap = argparse.ArgumentParser(description="Grade PENDING PropScout suggestions")
    ap.add_argument("--dry-run", action="store_true", help="print results, do not save")
    ap.add_argument("--now", help="override current time (ISO, for testing)")
    args = ap.parse_args(argv)
    now = M.now_utc()
    if args.now:
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
    counts, pending, total, dry = grade_all(now, args.dry_run)
    summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "nothing to grade"
    print(f"[grade] {summary}; still pending {pending}; log rows {total}" + (" (dry run)" if dry else ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
