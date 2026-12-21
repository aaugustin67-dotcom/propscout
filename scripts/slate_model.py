#!/usr/bin/env python3
"""PropScout slate ranking model shared by fetch_slates.py / grade_suggestions.py.

Score (0-100) = 0.40 * projectionGapPct + 0.30 * recentHitRate
              + 0.20 * matchupScore + 0.10 * lineValueVsMarket
Weights are re-normalized when a metric is missing. Each metric is normalized to
0..1 (0.5 = neutral). The browser (docs/app.js) mirrors this math so an edited line
re-scores the pick the same way.
"""
import math
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
WEIGHTS = {"projectionGapPct": 0.40, "recentHitRate": 0.30, "matchupScore": 0.20, "lineValueVsMarket": 0.10}
PROJ_DECAY = 0.85
PROJ_MATCHUP = 0.15  # multiplier swing: projection = weighted avg * (1 + 0.15 * (matchupOver - 0.5))
BAD_STATUS = re.compile(r"^(out|doubtful|injured reserve|ir|suspension|pup)", re.I)


def now_utc():
    return datetime.now(timezone.utc)


def today_et(now=None):
    return (now or now_utc()).astimezone(ET).strftime("%Y-%m-%d")


def et_date(iso):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(ET).strftime("%Y-%m-%d")
    except Exception:
        return str(iso or "")[:10]


def iso_utc(dt=None):
    return (dt or now_utc()).astimezone(timezone.utc).isoformat()


def clamp01(x):
    return max(0.0, min(1.0, x))


def _avg(vals):
    return sum(vals) / len(vals) if vals else None


def _median(vals):
    if not vals:
        return None
    s = sorted(vals)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def est_line(vals):
    """L10 median rounded to the nearest .5 (whole-number medians nudge to x.5)."""
    if not vals:
        return None
    l10 = vals[-10:]
    m, a = _median(l10), _avg(l10)
    r = round(m * 2) / 2
    if abs(r - round(r)) < 1e-9:
        lo, hi = r - 0.5, r + 0.5
        dlo, dhi = m - lo, hi - m
        r = lo if (dlo < dhi or (dlo == dhi and a is not None and a < m)) else hi
    return round(r, 1)


def hit_rate(vals, line, side):
    """side: +1 Over, -1 Under. Pushes are left out of n."""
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


def weighted_avg(values):
    """Recency-weighted average of the last 10 games (latest 1.0, each older x0.85)."""
    vals = values[-10:]
    if not vals:
        return None
    w = t = 0.0
    for i, v in enumerate(vals):
        k = len(vals) - 1 - i
        wt = PROJ_DECAY ** k
        w += wt
        t += wt * v
    return t / w


def projection(values, matchup_over):
    wa = weighted_avg(values)
    if wa is None:
        return None, None
    mult = 1 + PROJ_MATCHUP * ((matchup_over if matchup_over is not None else 0.5) - 0.5)
    return round(wa * mult, 2), round(wa, 2)


def score_pick(proj, line, side, hit10, matchup_over, market_line=None):
    """Compute the 0-100 score and its normalized components.

    proj: projection value; side: +1 Over / -1 Under; hit10: hit_rate() over L10 at line;
    matchup_over: 0..1 where >0.5 means the opponent allows more of this stat;
    market_line: live book line when available (else None).
    """
    scale = max(abs(line) * 0.30, 1.5)
    gap = (side * (proj - line)) / (2 * scale)
    comps = {
        "projectionGapPct": round(clamp01(0.5 + gap), 4),
        "recentHitRate": round(hit10["r"], 4) if hit10 else None,
        "matchupScore": round(clamp01(matchup_over if side > 0 else 1 - (matchup_over if matchup_over is not None else 0.5)), 4),
        "lineValueVsMarket": None,
    }
    if market_line is not None:
        # 0.5 = picking at the market line itself; better than market pushes it above 0.5.
        comps["lineValueVsMarket"] = round(clamp01(0.5 + side * (market_line - line) / (2 * scale)), 4)
    tw = sum(WEIGHTS[k] for k, v in comps.items() if v is not None)
    raw = sum(WEIGHTS[k] * v for k, v in comps.items() if v is not None)
    score = round(100 * raw / tw, 1) if tw else 0.0
    weights = {k: (round(WEIGHTS[k] / tw, 4) if (tw and comps[k] is not None) else 0) for k in WEIGHTS}
    edge_pct = round(side * (proj - line) / line * 100, 1) if line else 0.0
    return {
        "score": score, "edgePct": edge_pct, "components": comps,
        "normalizedWeights": weights, "scale": round(scale, 4),
    }


def defense_table(sport_logs, games, season, value_fn, pos_filter=None):
    """Per-team stat allowed per game (opponent defense), from decoded game logs.

    sport_logs: list of (player, rows) where rows are decoded log dicts with season/opp/game/team.
    games: list of final game dicts with home/away/season (hs/as not None).
    value_fn(row, player) -> number for this market (or None to skip the row).
    Returns {"avg": {team: v}, "rank": {team: 1..N}, "gp": {team: n}, "mu": mean, "sd": sd, "n": teams}
    Rank 1 = allows the least (toughest), N = allows the most (softest).
    """
    gp = {}
    allowed = {}
    for g in games:
        if g.get("season") != season or g.get("hs") is None:
            continue
        for t in (g.get("home"), g.get("away")):
            if t:
                gp[t] = gp.get(t, 0) + 1
    for player, rows in sport_logs:
        if pos_filter and player.get("pos") not in pos_filter:
            continue
        if player.get("pos") == "FB" and "RB" in (pos_filter or []):
            pass
        for r in rows:
            if r.get("season") != season:
                continue
            v = value_fn(r, player)
            if v is None:
                continue
            opp = r.get("opp")
            if opp:
                allowed[opp] = allowed.get(opp, 0.0) + float(v)
    teams = [t for t in gp if gp[t] > 0]
    avg = {t: (allowed.get(t, 0.0) / gp[t] if gp[t] else None) for t in teams}
    vals = [v for v in avg.values() if v is not None]
    mu = _avg(vals) if vals else None
    sd = math.sqrt(sum((v - mu) ** 2 for v in vals) / len(vals)) if vals else 0.0
    order = sorted(vals, reverse=True)  # rank 1 = fewest allowed
    asc = sorted(teams, key=lambda t: avg[t])
    rank = {t: i + 1 for i, t in enumerate(asc)}
    return {"avg": avg, "rank": rank, "gp": gp, "mu": mu, "sd": sd, "n": len(teams)}


def matchup_over(defense, team):
    """0..1: >0.5 when `team`'s defense allows more than league average of this stat."""
    if not defense or not team:
        return 0.5
    v = defense["avg"].get(team)
    mu, sd = defense.get("mu"), defense.get("sd")
    if v is None or mu is None or not sd:
        return 0.5
    return clamp01(0.5 + (v - mu) / (4 * sd))


def ordinal(n):
    if n is None:
        return "–"
    v = n % 100
    if 11 <= v <= 13:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"
