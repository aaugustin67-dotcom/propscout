#!/usr/bin/env python3
"""PropScout central category config (the 8 personal categories).

Python scripts import CATEGORIES / EXCLUSIONS from here. Running this file writes
docs/data/categories.json, which the browser app reads. One source of truth, no
duplicate list in the front end.

Leak exclusions (always filtered out of Top 10): NBA combo overs (PRA/PR/PA) and
NBA assists. No paid source and no API key are used anywhere in this project.
"""
import json
import os
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "docs", "data")
CATEGORIES_PATH = os.path.join(DATA_DIR, "categories.json")

NBA_POS = ["G", "F", "C"]

CATEGORIES = [
    {
        "id": "nfl_passing_yds", "sport": "NFL", "label": "Passing Yards", "short": "Passing Yds",
        "market": "Passing Yards", "marketKey": "pass_yds", "stat": "passing_yards",
        "positions": ["QB"], "positionLabel": "QB", "direction": "OVER", "strongestEdge": False,
        "badgeColor": "#22c55e", "icon": "🏈",
    },
    {
        "id": "nfl_rb_te_rec", "sport": "NFL", "label": "Receiving Yards", "short": "RB/TE Rec Yds",
        "market": "Receiving Yards", "marketKey": "rec_yds", "stat": "receiving_yards",
        "positions": ["RB", "TE"], "positionLabel": "RB/TE", "direction": "OVER", "strongestEdge": False,
        "badgeColor": "#16a34a", "icon": "🏈",
    },
    {
        "id": "nfl_wr_rec", "sport": "NFL", "label": "Receiving Yards", "short": "WR Rec Yds",
        "market": "Receiving Yards", "marketKey": "rec_yds", "stat": "receiving_yards",
        "positions": ["WR"], "positionLabel": "WR", "direction": "OVER", "strongestEdge": False,
        "badgeColor": "#38bdf8", "icon": "🏈",
    },
    {
        "id": "nba_2pt_made", "sport": "NBA", "label": "2-Pointers Made", "short": "2PT Made",
        "market": "2-Pointers Made", "marketKey": "two_pm", "stat": "two_pm",
        "positions": NBA_POS, "positionLabel": "All positions", "direction": "OVER", "strongestEdge": False,
        "badgeColor": "#f59e0b", "icon": "🏀",
    },
    {
        "id": "nba_points", "sport": "NBA", "label": "Points", "short": "Points",
        "market": "Points", "marketKey": "points", "stat": "pts",
        "positions": NBA_POS, "positionLabel": "All positions", "direction": "OVER", "strongestEdge": False,
        "badgeColor": "#fb923c", "icon": "🏀",
    },
    {
        "id": "nba_combo_unders", "sport": "NBA", "label": "PRA/PR/PA", "short": "Combo Unders",
        "market": "PRA/PR/PA", "marketKey": "combo", "comboKeys": ["pra", "pr", "pa"], "stat": "pra",
        "positions": NBA_POS, "positionLabel": "All positions", "direction": "UNDER", "strongestEdge": False,
        "badgeColor": "#a78bfa", "icon": "🏀",
    },
    {
        "id": "nhl_sog", "sport": "NHL", "label": "Shots on Goal", "short": "Shots on Goal",
        "market": "Shots on Goal", "marketKey": "sog", "stat": "sog",
        "positions": ["F", "D"], "positionLabel": "F/D", "direction": "BOTH", "strongestEdge": True,
        "badgeColor": "#06b6d4", "icon": "🏒",
    },
    {
        "id": "nhl_assists", "sport": "NHL", "label": "Assists", "short": "Assists",
        "market": "Assists", "marketKey": "assists", "stat": "assists",
        "positions": ["F", "D"], "positionLabel": "F/D", "direction": "OVER", "strongestEdge": False,
        "badgeColor": "#eab308", "icon": "🏒",
    },
]

# Leak exclusions: always filtered out of the Top 10 pool and the Top Picks page.
EXCLUSIONS = [
    {"id": "nba_combo_overs", "sport": "NBA", "marketKeys": ["combo", "pra", "pr", "pa"],
     "directions": ["OVER"], "label": "NBA Combo Overs (PRA/PR/PA)"},
    {"id": "nba_assists", "sport": "NBA", "marketKeys": ["assists"],
     "directions": ["OVER", "UNDER"], "label": "NBA Assists"},
]

# Stat registry: sport -> market key -> stat column / function name in that sport's data.
STAT_KEYS = {
    "NFL": {"pass_yds": "passing_yards", "rec_yds": "receiving_yards"},
    "NBA": {"points": "pts", "two_pm": "two_pm", "pra": "pra", "pr": "pr", "pa": "pa"},
    "NHL": {"sog": "sog", "assists": "assists"},
}

MARKET_LABELS = {
    "pass_yds": "Passing Yards", "rec_yds": "Receiving Yards",
    "points": "Points", "two_pm": "2-Pointers Made",
    "pra": "PRA", "pr": "PR", "pa": "PA", "combo": "PRA/PR/PA",
    "sog": "Shots on Goal", "assists": "Assists",
}


def _base_obj():
    return {
        "version": 1,
        "updated": datetime.now(timezone.utc).isoformat(),
        "categories": CATEGORIES,
        "exclusions": EXCLUSIONS,
    }


def write_categories(path=CATEGORIES_PATH):
    """Write docs/data/categories.json (read by app.js)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    obj = _base_obj()
    with open(path, "w") as f:
        json.dump(obj, f, indent=2)
    return obj


def load_categories(path=CATEGORIES_PATH):
    """Read categories.json when present; otherwise fall back to the embedded copy."""
    try:
        with open(path) as f:
            d = json.load(f)
        if d.get("categories"):
            return d
    except Exception:
        pass
    return _base_obj()


def category(cat_id):
    for c in CATEGORIES:
        if c["id"] == cat_id:
            return c
    return None


def is_excluded(sport, market_key, direction):
    """Return the exclusion rule when (sport, market, direction) must be filtered out."""
    sport = (sport or "").upper()
    mk = (market_key or "").lower()
    dr = (direction or "").upper()
    for ex in EXCLUSIONS:
        if ex.get("sport", "").upper() != sport:
            continue
        keys = [k.lower() for k in ex.get("marketKeys", [])]
        dirs = [d.upper() for d in ex.get("directions", ["OVER", "UNDER"])]
        if mk in keys and dr in dirs:
            return ex
    return None


if __name__ == "__main__":
    obj = write_categories()
    print(f"wrote {CATEGORIES_PATH} ({len(obj['categories'])} categories, {len(obj['exclusions'])} exclusions)")
