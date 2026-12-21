#!/usr/bin/env python3
"""Build today's Top 10 per category -> docs/data/top_picks.json, and append new
PENDING rows to docs/data/suggestions_log.json.

Free data only (no paid source, no API key). The sport builders (build_data.py,
build_nhl.py, build_nba.py) refresh the stats first; this script reads
  docs/data/{stats,games,injuries,props}.json          (NFL)
  docs/data/nhl/{stats,games,injuries,props}.json      (NHL)
  docs/data/nba/{stats,games,injuries,props}.json      (NBA)
and ranks players on teams with a game in the next SLATE_HOURS hours (default 30).

Score (0-100) = 0.40*projectionGapPct + 0.30*recentHitRate + 0.20*matchupScore
              + 0.10*lineValueVsMarket, re-normalized when a metric is missing.
Est. Line = player's L10 median (rounded to nearest .5) when no live prop line is
loaded; live lines are marked lineSource "live".
Leak exclusions (NBA combo overs, NBA assists) are always filtered out.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C
import free_sources as F
import recent_form as RF
import slate_model as M

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "docs", "data")
SLATE_HOURS = float(os.environ.get("SLATE_HOURS", "30"))
TOP_N = int(os.environ.get("TOP_N", "10"))

STAT_LABEL = {
    "pass_yds": "pass yds", "rec_yds": "rec yds", "points": "pts", "two_pm": "2PT",
    "pra": "PRA", "pr": "PR", "pa": "PA", "sog": "SOG", "assists": "assists",
}


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def save(path, obj, pretty=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2 if pretty else None, separators=None if pretty else (",", ":"))


def parse_ko(ko):
    try:
        return datetime.fromisoformat(str(ko).replace("Z", "+00:00"))
    except Exception:
        return None


def in_window(ko, now):
    dt = parse_ko(ko)
    return bool(dt and now < dt <= now + timedelta(hours=SLATE_HOURS))


def sides_for(cat):
    d = (cat.get("direction") or "OVER").upper()
    if d == "BOTH":
        return [1, -1]
    if d == "UNDER":
        return [-1]
    return [1]


def find_injury(items, name, team=None, pid=None):
    if not items:
        return None
    if pid:
        for i in items:
            if i.get("pid") and str(i.get("pid")) == str(pid):
                return i
    nn = F.norm(name)
    cand = [i for i in items if F.norm(i.get("name")) == nn and (not team or i.get("team") == team)]
    if not cand:
        cand = [i for i in items if F.norm(i.get("name")) == nn]
    return cand[0] if cand else None


def injury_state(i):
    """-> (excluded, label). Out/Doubtful/IR are excluded; Questionable/DTD stay with a badge."""
    if not i:
        return False, None
    st = i.get("status") or ""
    if not st or re.match(r"^(active|available)", st, re.I):
        return False, None
    if M.BAD_STATUS.match(st):
        return True, st
    return False, st


def live_line(lines, player_name, pid, market_key, ko):
    """Consensus live book line for this player + market if props.json has one."""
    if not lines:
        return None
    nn = F.norm(player_name)
    rows = []
    ko_dt = parse_ko(ko)
    for l in lines:
        if str(l.get("market") or "").lower() != market_key.lower():
            continue
        if pid and l.get("pid") and str(l.get("pid")) != str(pid):
            continue
        if F.norm(l.get("player") or l.get("name")) != nn:
            continue
        if l.get("over") is None and l.get("under") is None:
            continue
        com = parse_ko(l.get("commence"))
        if com and ko_dt and abs((com - ko_dt).total_seconds()) > 12 * 3600:
            continue
        try:
            rows.append(float(l.get("line")))
        except (TypeError, ValueError):
            continue
    if not rows:
        return None
    cnt = {}
    for x in rows:
        cnt[x] = cnt.get(x, 0) + 1
    mx = max(cnt.values())
    cands = sorted(k for k, v in cnt.items() if v == mx)
    return cands[len(cands) // 2]


# ---------------- market data: prop odds + game total money share ----------------
BOOK_ORDER = ["DraftKings", "FanDuel", "BetMGM", "BetRivers", "BetOnline.ag", "Bovada", "Dabble"]
AN_URL = "https://api.actionnetwork.com/web/v2/scoreboard/publicbetting"
AN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
# Action Network team codes -> the codes used in our games/props files.
AN_ALIAS = {
    "NBA": {"NYK": "NY", "NOP": "NO", "SAS": "SA", "GSW": "GS", "WAS": "WSH", "BRK": "BKN",
            "CHO": "CHA", "PHO": "PHX", "UTAH": "UTA"},
    "NHL": {"WAS": "WSH", "TB": "TBL", "NJ": "NJD", "LA": "LAK", "SJ": "SJS"},
    "NFL": {"WSH": "WAS", "LAR": "LA", "JAC": "JAX", "LVR": "LV"},
}


def am_num(v):
    """American odds value as int, or None."""
    if v is None or v == "":
        return None
    try:
        return int(round(float(str(v).replace("+", ""))))
    except (TypeError, ValueError):
        return None


def prop_odds(props_lines, player_name, pid, market_key, line, ko):
    """Best Over/Under American odds at this exact line from the free book feed
    (props.json), plus every book's quote at the same line. None when no live line."""
    if line is None or not props_lines:
        return None
    nn = F.norm(player_name)
    ko_dt = parse_ko(ko)
    books = {}
    for l in props_lines:
        if str(l.get("market") or "").lower() != market_key.lower():
            continue
        if pid and l.get("pid") and str(l.get("pid")) != str(pid):
            continue
        if F.norm(l.get("player") or l.get("name")) != nn:
            continue
        com = parse_ko(l.get("commence"))
        if com and ko_dt and abs((com - ko_dt).total_seconds()) > 12 * 3600:
            continue
        try:
            ll = float(l.get("line"))
        except (TypeError, ValueError):
            continue
        if abs(ll - float(line)) > 1e-9:
            continue
        o, u = am_num(l.get("over")), am_num(l.get("under"))
        if o is None and u is None:
            continue
        book = l.get("book") or "Book"
        cur = books.setdefault(book, {"book": book, "over": None, "under": None})
        if o is not None:
            cur["over"] = o if cur["over"] is None else max(cur["over"], o)
        if u is not None:
            cur["under"] = u if cur["under"] is None else max(cur["under"], u)
    if not books:
        return None

    def best(key):
        cands = [(b[key], b["book"]) for b in books.values() if b.get(key) is not None]
        if not cands:
            return None
        odds, book = max(cands, key=lambda x: x[0])
        return {"odds": odds, "book": book}

    rows = sorted(books.values(), key=lambda b: (BOOK_ORDER.index(b["book"]) if b["book"] in BOOK_ORDER else 99, b["book"]))
    return {"line": float(line), "over": best("over"), "under": best("under"), "books": rows}


def dabble_quotes(props_lines):
    """Dabble quotes from props.json, keyed by (normalized player name, market).
    Empty when Dabble has no posted props for the slate, so callers can fall back."""
    out = {}
    for l in props_lines or []:
        if str(l.get("book") or "").lower() != "dabble":
            continue
        o, u = am_num(l.get("over")), am_num(l.get("under"))
        if o is None and u is None:
            continue
        try:
            ln = float(l.get("line"))
        except (TypeError, ValueError):
            continue
        key = (F.norm(l.get("player") or l.get("name") or ""), str(l.get("market") or "").lower())
        out.setdefault(key, {"line": ln, "over": o, "under": u})
    return out


def plus_day(ymd, days=1):
    try:
        return (datetime.strptime(ymd, "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d")
    except Exception:
        return ymd


def an_abbr(sport, ab):
    ab = (ab or "").upper()
    return AN_ALIAS.get(sport, {}).get(ab, ab)


def parse_an_games(payload, sport):
    """Action Network public betting payload -> [{away, home, line, over, under, ...}].
    Only the game's total market (Over/Under) is kept."""
    out = []
    for g in (payload or {}).get("games") or []:
        if (g.get("status") or "") != "scheduled":
            continue
        teams = g.get("teams") or []
        if len(teams) != 2:
            continue
        by_id = {t.get("id"): t for t in teams}
        at = by_id.get(g.get("away_team_id")) or teams[0]
        ht = by_id.get(g.get("home_team_id")) or teams[1]
        mk = ((g.get("markets") or {}).get("15") or {}).get("event") or {}
        tot = mk.get("total") or []

        def side(s):
            if not s:
                return None
            bi = s.get("bet_info") or {}
            money = (bi.get("money") or {}).get("percent")
            bets = (bi.get("tickets") or {}).get("percent")
            if not money and not bets:  # Action Network posts 0/0 before splits are reported
                money = bets = None
            return {"odds": am_num(s.get("odds")), "line": s.get("value"),
                    "moneyPct": money, "betsPct": bets}

        over = side(next((s for s in tot if str(s.get("side") or "").lower() == "over"), None))
        under = side(next((s for s in tot if str(s.get("side") or "").lower() == "under"), None))
        if not over and not under:
            continue
        out.append({
            "sport": sport, "away": an_abbr(sport, at.get("abbr")), "home": an_abbr(sport, ht.get("abbr")),
            "line": (over or under or {}).get("line"), "over": over, "under": under,
            "gameId": g.get("id"), "start": g.get("start_time"), "numBets": g.get("num_bets"),
        })
    return out


def action_totals(slate_date):
    """Game total Over/Under odds, % money and % bets from Action Network's free public
    betting feed (book 15 consensus), for upcoming NFL / NBA / NHL games. Game totals
    only: sportsbooks do not publish player-prop money/bet splits for free."""
    out = {}
    for sport, key in (("NFL", "nfl"), ("NBA", "nba"), ("NHL", "nhl")):
        games, seen = [], set()
        dates = [slate_date] if sport == "NFL" else [slate_date, plus_day(slate_date, 1)]
        for ds in dates:
            url = f"{AN_URL}/{key}?bookIds=15&periods=event"
            if sport != "NFL":
                url += "&date=" + ds.replace("-", "")
            try:
                raw, _ = F.fetch_text(url, timeout=25, tries=2,
                                      headers={"User-Agent": AN_UA, "Accept": "application/json"})
                payload = json.loads(raw)
            except Exception as e:  # noqa: BLE001 - market data must never stop the slate
                print(f"[slates] Action Network {sport} {ds}: {e}", file=sys.stderr)
                continue
            for g in parse_an_games(payload, sport):
                if g["gameId"] in seen:
                    continue
                seen.add(g["gameId"])
                games.append(g)
        out[sport] = games
    return out


def match_game_total(pick, totals):
    sport = pick.get("sport")
    pair = {an_abbr(sport, pick.get("team")), an_abbr(sport, pick.get("opponent"))}
    for g in totals.get(sport, []):
        if {g.get("away"), g.get("home")} == pair:
            return {"line": g.get("line"), "over": g.get("over"), "under": g.get("under"),
                    "numBets": g.get("numBets"), "gameId": g.get("gameId"),
                    "source": "Action Network public betting (consensus, book 15)"}
    return None


def make_pick(cat, player, pid, team, opp, home, game, market_key, market_label, values, side,
              defense, injuries, props_lines, extra_trend, slate_date, live_mk=None, stat_label=None,
              dabble_quote=None):
    vals = [float(v) for v in values[-10:]]
    if len(vals) < 5:
        return None
    est = M.est_line(vals)
    if est is None:
        return None
    ko = game.get("ko")
    if dabble_quote is not None:
        # Dabble is the target app: use the exact line Dabble posts for this prop.
        live = float(dabble_quote["line"])
    else:
        live = live_line(props_lines, player.get("name") or "", pid, live_mk or market_key, ko)
    line = float(live) if live is not None else est
    line_source = "live" if live is not None else "est"
    odds = prop_odds(props_lines, player.get("name") or "", pid, live_mk or market_key, live, ko) if live is not None else None
    dab = None
    if dabble_quote is not None:
        dab = {"line": live, "over": dabble_quote.get("over"), "under": dabble_quote.get("under"),
               "side": dabble_quote.get("over") if side > 0 else dabble_quote.get("under")}
    match = M.matchup_over(defense, opp)
    proj, _wa = M.projection(vals, match)
    if proj is None:
        return None
    hit10 = M.hit_rate(vals, line, side)
    l5 = M.hit_rate(vals[-5:], line, side)
    sc = M.score_pick(proj, line, side, hit10, match, market_line=live if live is not None else None)
    inj = find_injury(injuries, player.get("name") or "", team, pid)
    excluded, inj_status = injury_state(inj)
    if excluded:
        return None

    def hp(h):
        return f"{round(h['r'] * 100)}%" if h else "–"

    trend = f"L5 {hp(l5)} · L10 {hp(hit10)}"
    if extra_trend:
        trend += f" · {extra_trend}"
    if inj_status:
        trend += f" · {inj_status}"
    lab = stat_label or STAT_LABEL.get(market_key, market_label.lower())
    note = f"Proj {proj} vs {'live' if live is not None else 'est'} line {line} ({sc['edgePct']:+.1f}%)"
    if defense and defense.get("avg", {}).get(opp) is not None and defense.get("rank", {}).get(opp):
        note += (f" · {opp} allows {defense['avg'][opp]:.1f} {lab}/g "
                 f"({M.ordinal(defense['rank'][opp])} of {defense['n']})")
    pick_id = f"{slate_date}_{cat['id']}_{F.slug(player.get('name') or '')}_{market_key}_{'over' if side > 0 else 'under'}"
    return {
        "id": pick_id, "date": slate_date, "sport": cat["sport"], "categoryId": cat["id"], "rank": 0,
        "player": player.get("name") or "", "playerId": str(pid), "img": player.get("img") or "",
        "team": team, "opponent": opp, "home": bool(home), "eventId": str(game.get("id")),
        "gameTime": ko, "market": market_label, "marketKey": market_key, "marketLabel": market_label,
        "direction": "OVER" if side > 0 else "UNDER",
        "line": line, "lineSource": line_source, "marketLine": live,
        "odds": odds, "dabble": dab, "gameTotal": None,
        "projection": round(proj, 2), "edgePct": sc["edgePct"], "score": sc["score"],
        "components": sc["components"], "normalizedWeights": sc["normalizedWeights"],
        "hitL5": l5, "hitL10": hit10,
        "avgL5": round(RF.avg(vals[-5:]), 2) if vals else None,
        "avgL10": round(RF.avg(vals[-10:]), 2), "medianL10": round(RF.median(vals[-10:]), 2),
        "values": [round(v, 1) for v in vals],
        "trend": trend, "note": note,
        "injury": ({"status": inj_status} if inj_status else None),
        "status": "PENDING", "actualValue": None, "gradedAt": None, "userPlayed": False,
    }


def top_n(cands, n=TOP_N):
    cands.sort(key=lambda p: (-p["score"], -p["edgePct"], -p["projection"]))
    out, seen = [], set()
    for p in cands:
        if p["playerId"] in seen:
            continue
        seen.add(p["playerId"])
        q = dict(p)
        q["rank"] = len(out) + 1
        out.append(q)
        if len(out) >= n:
            break
    return out


def _slate_team_game(games, now, sport_dir=""):
    team_game = {}
    for g in games:
        if g.get("hs") is not None or g.get("state") == "FINAL":
            continue
        if not in_window(g.get("ko"), now):
            continue
        if g.get("home"):
            team_game[g["home"]] = (g, g["away"], True)
        if g.get("away"):
            team_game[g["away"]] = (g, g["home"], False)
    return team_game


# ---------------- NFL ----------------
def nfl_slate(now, slate_date):
    stats = load(os.path.join(DATA, "stats.json"), None)
    if not stats:
        return []
    games_json = load(os.path.join(DATA, "games.json"), {"upcoming": [], "games": []})
    injuries = load(os.path.join(DATA, "injuries.json"), {"items": []}).get("items", [])
    props_lines = load(os.path.join(DATA, "props.json"), {"lines": []}).get("lines", [])
    dabble = dabble_quotes(props_lines)
    players = stats.get("players") or {}
    logs = RF.decode_logs(stats)
    season = stats.get("season")
    team_game = _slate_team_game(games_json.get("upcoming") or games_json.get("games") or [], now)
    if not team_game:
        return []
    sport_logs = [(players[pid], rows) for pid, rows in logs.items() if pid in players]

    def tbl(stat, posf):
        return M.defense_table(sport_logs, games_json.get("games", []), season,
                               lambda r, p, stat=stat: r.get(stat, 0) or 0, posf)

    defs = {"pass_yds": tbl("passing_yards", {"QB"}),
            "rec_rbte": tbl("receiving_yards", {"RB", "TE"}),
            "rec_wr": tbl("receiving_yards", {"WR"})}
    out = []
    for cat in C.CATEGORIES:
        if cat["sport"] != "NFL":
            continue
        cands = []
        for pid, p in players.items():
            if p.get("team") not in team_game or p.get("pos") not in cat["positions"]:
                continue
            rows = logs.get(pid) or []
            if len(rows) < 5:
                continue
            g, opp, home = team_game[p["team"]]
            l5 = rows[-5:]
            dab = dabble.get((F.norm(p.get("name") or ""), cat["marketKey"])) if dabble else None
            if dabble and not dab:
                continue  # NFL Top 10 lists only props Dabble actually posts
            if cat["marketKey"] == "pass_yds":
                att = sum((r.get("attempts") or 0) for r in l5) / len(l5)
                if att < 15:
                    continue
                extra, defkey = f"{att:.1f} ATT/g", "pass_yds"
            else:
                tgt = sum((r.get("targets") or 0) for r in l5) / len(l5)
                if tgt < (3 if p.get("pos") == "WR" else 2):
                    continue
                extra = f"{tgt:.1f} TGT/g"
                defkey = "rec_wr" if p.get("pos") == "WR" else "rec_rbte"
            vals = [float(r.get(cat["stat"], 0) or 0) for r in rows]
            for side in sides_for(cat):
                pk = make_pick(cat, p, pid, p["team"], opp, home, g, cat["marketKey"], cat["market"], vals, side, defs[defkey], injuries, props_lines, extra, slate_date, dabble_quote=dab)
                if pk:
                    cands.append(pk)
        out += top_n(cands)
    return out


# ---------------- NBA ----------------
def nba_slate(now, slate_date):
    stats = load(os.path.join(DATA, "nba", "stats.json"), None)
    if not stats:
        return []
    games_json = load(os.path.join(DATA, "nba", "games.json"), {"upcoming": [], "games": []})
    injuries = load(os.path.join(DATA, "nba", "injuries.json"), {"items": []}).get("items", [])
    props_lines = load(os.path.join(DATA, "nba", "props.json"), {"lines": []}).get("lines", [])
    players = stats.get("players") or {}
    logs = RF.decode_logs(stats)
    season = stats.get("season")
    team_game = _slate_team_game(games_json.get("upcoming") or [], now)
    if not team_game:
        return []
    sport_logs = [(players[pid], rows) for pid, rows in logs.items() if pid in players]

    def tbl(stat):
        return M.defense_table(sport_logs, games_json.get("games", []), season,
                               lambda r, p, stat=stat: r.get(stat, 0) or 0, None)

    defs = {k: tbl(k) for k in ("pts", "two_pm", "pra", "pr", "pa")}
    out = []
    for cat in C.CATEGORIES:
        if cat["sport"] != "NBA":
            continue
        cands = []
        mks = cat.get("comboKeys") or [cat["marketKey"]]
        for pid, p in players.items():
            if p.get("team") not in team_game or p.get("pos") not in cat["positions"]:
                continue
            rows = logs.get(pid) or []
            cur = [r for r in rows if r.get("season") == season]
            if len(cur) < 5 or len(rows) < 5:
                continue
            g, opp, home = team_game[p["team"]]
            l5 = rows[-5:]
            mins = sum((r.get("min") or 0) for r in l5) / len(l5)
            if mins < (12 if cat["id"] == "nba_2pt_made" else 15):
                continue
            extra = f"{mins:.1f} MIN/g"
            for mk in mks:
                if C.is_excluded(cat["sport"], mk, "OVER" if cat["direction"] == "OVER" else cat["direction"]):
                    continue
                stat = C.STAT_KEYS["NBA"].get(mk)
                if not stat:
                    continue
                vals = [float(r.get(stat, 0) or 0) for r in rows]
                label = C.MARKET_LABELS.get(mk, cat["market"])
                for side in sides_for(cat):
                    d_side = "OVER" if side > 0 else "UNDER"
                    if C.is_excluded("NBA", mk, d_side):
                        continue
                    pk = make_pick(cat, p, pid, p["team"], opp, home, g, mk, label, vals, side,
                                   defs[stat], injuries, props_lines, extra, slate_date,
                                   live_mk=mk, stat_label=STAT_LABEL.get(mk, label.lower()))
                    if pk:
                        cands.append(pk)
        out += top_n(cands)
    return out


# ---------------- NHL ----------------
def nhl_slate(now, slate_date):
    stats = load(os.path.join(DATA, "nhl", "stats.json"), None)
    if not stats:
        return []
    games_json = load(os.path.join(DATA, "nhl", "games.json"), {"upcoming": [], "games": []})
    injuries = load(os.path.join(DATA, "nhl", "injuries.json"), {"items": []}).get("items", [])
    props_lines = load(os.path.join(DATA, "nhl", "props.json"), {"lines": []}).get("lines", [])
    players = stats.get("players") or {}
    logs = RF.decode_logs(stats)
    season = stats.get("season")
    team_game = _slate_team_game(games_json.get("upcoming") or [], now)
    if not team_game:
        return []
    sport_logs = [(players[pid], rows) for pid, rows in logs.items()
                  if pid in players and players[pid].get("pos") in ("F", "D")]

    def tbl(stat):
        return M.defense_table(sport_logs, games_json.get("games", []), season,
                               lambda r, p, stat=stat: r.get(stat, 0) or 0, {"F", "D"})

    defs = {"sog": tbl("sog"), "assists": tbl("assists")}
    out = []
    for cat in C.CATEGORIES:
        if cat["sport"] != "NHL":
            continue
        cands = []
        for pid, p in players.items():
            if p.get("team") not in team_game or p.get("pos") not in cat["positions"]:
                continue
            rows = logs.get(pid) or []
            cur = [r for r in rows if r.get("season") == season]
            if len(cur) < 2 or len(rows) < 5:
                continue
            g, opp, home = team_game[p["team"]]
            l5 = rows[-5:]
            toi = sum((r.get("toi") or 0) for r in l5) / len(l5)
            if toi < 12:
                continue
            vals = [float(r.get(cat["stat"], 0) or 0) for r in rows]
            extra = f"{toi:.1f} TOI/g"
            for side in sides_for(cat):
                pk = make_pick(cat, p, pid, p["team"], opp, home, g, cat["marketKey"], cat["market"],
                               vals, side, defs[cat["marketKey"]], injuries, props_lines, extra, slate_date)
                if pk:
                    cands.append(pk)
        out += top_n(cands)
    return out


def suggestion_row(p):
    keys = ["id", "date", "sport", "categoryId", "rank", "player", "team", "opponent", "market",
            "marketKey", "marketLabel", "direction", "line", "lineSource", "projection", "edgePct",
            "score", "status", "actualValue", "gradedAt", "userPlayed", "eventId", "playerId",
            "gameTime", "home", "img", "trend", "note", "injury", "odds", "dabble", "gameTotal"]
    return {k: p.get(k) for k in keys}


def build(now=None, write=True):
    """Build top picks + log rows. Returns (top_picks_obj, suggestions_obj, added_count)."""
    now = now or M.now_utc()
    slate_date = M.today_et(now)
    config_obj = C.write_categories() if write else C.load_categories()
    picks = []
    for fn in (nfl_slate, nba_slate, nhl_slate):
        try:
            got = fn(now, slate_date)
            picks += got
            print(f"[slates] {fn.__name__}: {len(got)} picks", file=sys.stderr)
        except Exception as e:  # noqa: BLE001 - one sport failing must not stop the others
            import traceback
            traceback.print_exc()
            print(f"[slates] {fn.__name__} error: {e}", file=sys.stderr)
    # Leak exclusions are always applied, even if a future builder forgets them.
    picks = [p for p in picks if not C.is_excluded(p["sport"], p["marketKey"], p["direction"])]
    order = {c["id"]: i for i, c in enumerate(C.CATEGORIES)}
    picks.sort(key=lambda p: (order.get(p["categoryId"], 99), p["rank"]))
    totals = action_totals(slate_date) if picks else {}
    for p in picks:
        p["gameTotal"] = match_game_total(p, totals)
    by_cat = {}
    for p in picks:
        by_cat.setdefault(p["categoryId"], []).append(p["id"])
    top = {
        "updated": M.iso_utc(now), "date": slate_date, "generatedAt": M.iso_utc(now),
        "windowHours": SLATE_HOURS, "topN": TOP_N,
        "categories": C.CATEGORIES, "exclusions": C.EXCLUSIONS,
        "picks": picks, "byCategory": by_cat,
        "counts": {k: len(v) for k, v in by_cat.items()},
        "oddsSource": ("Prop odds: best Over/Under American price at the pick's line from free book "
                       "quotes in props.json (DraftKings, FanDuel, BetMGM, BetRivers, BetOnline.ag, "
                       "Bovada, Dabble). Est. lines have no book odds."),
        "dabbleSource": ("NFL Top 10 picks are limited to props Dabble posts and use Dabble's line and "
                          "price. NBA and NHL have no free Dabble feed: their lines are model lines."),
        "gameTotalSource": ("Game total Over/Under odds, % money and % bets: Action Network public "
                            "betting feed, book 15 consensus. Player-prop money share is not published free."),
        "marketUpdated": M.iso_utc(now) if any(p.get("gameTotal") or p.get("odds") for p in picks) else None,
        "note": ("Score = 0.40*projectionGapPct + 0.30*recentHitRate + 0.20*matchupScore "
                 "+ 0.10*lineValueVsMarket (weights re-normalized when a metric is missing). "
                 "Est. Line = player's L10 median rounded to the nearest .5. "
                 "Filtered out: NBA combo overs (PRA/PR/PA), NBA assists."),
    }
    log_path = os.path.join(DATA, "suggestions_log.json")
    slog = load(log_path, {"updated": None, "count": 0, "suggestions": []})
    rows = slog.get("suggestions") or []
    idx = {r.get("id"): i for i, r in enumerate(rows)}
    added = 0
    for p in picks:
        row = suggestion_row(p)
        i = idx.get(p["id"])
        if i is not None:
            # Pending rows follow the current pick (for example, Dabble's line once loaded).
            old = rows[i]
            if (old.get("status") or "PENDING").upper() == "PENDING":
                keep = {k: old.get(k) for k in ("actualValue", "gradedAt", "userPlayed")}
                old.update(row)
                old.update(keep)
                old["status"] = "PENDING"
            continue
        rows.append(row)
        idx[p["id"]] = len(rows) - 1
        added += 1
    rows.sort(key=lambda r: (r.get("date") or "", r.get("sport") or "", r.get("categoryId") or "",
                             r.get("rank") or 99, r.get("player") or ""))
    slog = {"updated": M.iso_utc(now), "count": len(rows), "suggestions": rows}
    if write:
        save(os.path.join(DATA, "top_picks.json"), top, pretty=False)
        save(log_path, slog, pretty=False)
    return top, slog, added


def main():
    top, slog, added = build()
    n_cat = len([k for k, v in top["counts"].items() if v])
    print(f"[slates] wrote top_picks.json: {len(top['picks'])} picks across {n_cat} categories; "
          f"appended {added} PENDING row(s); suggestions_log now {len(slog['suggestions'])} rows", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
