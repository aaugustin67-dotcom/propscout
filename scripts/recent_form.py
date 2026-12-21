#!/usr/bin/env python3
"""L5/L10 averages and hit rates for NBA and NHL (and the shared estimators).

The same math is mirrored in docs/app.js so editing a line in the browser
re-scores a pick exactly the way the Python slate script does.
"""
import json
import os
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "docs", "data")

# sport -> market key -> stat column used in that sport's stats.json logs
TREND_MARKETS = {
    "NBA": {"points": "pts", "two_pm": "two_pm", "pra": "pra", "pr": "pr", "pa": "pa"},
    "NHL": {"sog": "sog", "assists": "assists"},
}
SPORT_DIR = {"NBA": "nba", "NHL": "nhl"}


def avg(vals):
    return sum(vals) / len(vals) if vals else None


def median(vals):
    if not vals:
        return None
    s = sorted(vals)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def est_line(vals):
    """Estimated line: L10 median rounded to the nearest .5 (integer medians are nudged
    to the closer side of x.5; a tie breaks toward the mean)."""
    if not vals:
        return None
    m = median(vals)
    a = avg(vals)
    r = round(m * 2) / 2
    if abs(r - round(r)) < 1e-9:  # whole number -> move to x.5
        lo, hi = r - 0.5, r + 0.5
        dlo, dhi = m - lo, hi - m
        if dlo < dhi or (dlo == dhi and a is not None and a < m):
            r = lo
        else:
            r = hi
    return round(r, 1)


def hit_rate(vals, line, side):
    """Hit rate of side (+1 over, -1 under) at line. Pushes are left out of n."""
    if not vals or line is None:
        return None
    h = n = 0
    for v in vals:
        if v == line:
            continue
        n += 1
        if (v > line) if side > 0 else (v < line):
            h += 1
    if not n:
        return None
    return {"h": h, "n": n, "r": round(h / n, 4)}


def decode_logs(stats):
    """stats.json -> {player_id: [ {column: value}, ... ]} using the skater columns."""
    cols = stats.get("cols") or []
    out = {}
    for pid, rows in (stats.get("logs") or {}).items():
        out[pid] = [dict(zip(cols, row)) if not isinstance(row, dict) else row for row in rows]
    return out


def values_for(logs, pid, stat):
    return [float(r.get(stat) or 0) for r in logs.get(pid, [])]


def form(values):
    """L5 / L10 averages and medians from a game-value list (oldest -> newest)."""
    l5 = values[-5:]
    l10 = values[-10:]
    return {
        "l5": {"avg": round(avg(l5), 2) if l5 else None, "med": round(median(l5), 2) if l5 else None},
        "l10": {"avg": round(avg(l10), 2) if l10 else None, "med": round(median(l10), 2) if l10 else None},
        "n": len(values),
    }


def market_form(vals):
    """Everything the ranker needs for one market: L5/L10 avg+median, est line, hit rates."""
    l10 = vals[-10:]
    line = est_line(l10) if len(l10) >= 3 else None
    out = {
        "values": [round(v, 1) for v in l10],
        "n": len(vals),
        "l5": form(vals)["l5"],
        "l10": form(vals)["l10"],
        "estLine": line,
        "hitL5": {"over": hit_rate(vals[-5:], line, 1), "under": hit_rate(vals[-5:], line, -1)} if line is not None else None,
        "hitL10": {"over": hit_rate(l10, line, 1), "under": hit_rate(l10, line, -1)} if line is not None else None,
    }
    return out


def build_trends(sport, stats):
    """Build the trends.json payload for one sport (NBA or NHL)."""
    sport = sport.upper()
    markets = TREND_MARKETS.get(sport, {})
    logs = decode_logs(stats)
    players = stats.get("players") or {}
    out_players = {}
    for pid, pl in players.items():
        if not logs.get(pid):
            continue
        if sport == "NHL" and pl.get("pos") == "G":
            continue
        mk = {}
        for market, stat in markets.items():
            vals = values_for(logs, pid, stat)
            if len(vals) < 3:
                continue
            mk[market] = market_form(vals)
        if not mk:
            continue
        out_players[pid] = {
            "name": pl.get("name"), "pos": pl.get("pos"), "team": pl.get("team"),
            "gp": len(logs.get(pid)), "markets": mk,
        }
    return {
        "updated": datetime.now(timezone.utc).isoformat(),
        "sport": sport,
        "season": stats.get("season"),
        "markets": markets,
        "players": out_players,
    }


def save_trends(sport, stats):
    sport = sport.upper()
    d = os.path.join(DATA, SPORT_DIR[sport])
    os.makedirs(d, exist_ok=True)
    obj = build_trends(sport, stats)
    with open(os.path.join(d, "trends.json"), "w") as f:
        json.dump(obj, f, separators=(",", ":"))
    return obj


if __name__ == "__main__":
    # Optional standalone use: python scripts/recent_form.py [NBA|NHL]
    import sys
    which = [a.upper() for a in sys.argv[1:]] or ["NBA", "NHL"]
    for sp in which:
        path = os.path.join(DATA, SPORT_DIR[sp], "stats.json")
        if not os.path.exists(path):
            print(f"skip {sp}: no stats.json")
            continue
        with open(path) as f:
            st = json.load(f)
        obj = save_trends(sp, st)
        print(f"{sp}: {len(obj['players'])} players, {len(obj['markets'])} markets -> {SPORT_DIR[sp]}/trends.json")
