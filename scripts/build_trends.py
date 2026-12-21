#!/usr/bin/env python3
"""Build docs/data/nba/trends.json and docs/data/nhl/trends.json.

Each player/market gets L5/L10 averages and medians, an estimated line (L10 median,
rounded to the nearest .5) and Over/Under hit rates for L5 and L10 at that line.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recent_form as RF


def main():
    rc = 0
    for sport in ("NBA", "NHL"):
        path = os.path.join(RF.DATA, RF.SPORT_DIR[sport], "stats.json")
        if not os.path.exists(path):
            print(f"[trends] skip {sport}: no stats.json", file=sys.stderr)
            continue
        try:
            with open(path) as f:
                st = json.load(f)
            obj = RF.save_trends(sport, st)
            print(f"[trends] {sport}: {len(obj['players'])} players, {len(obj['markets'])} markets", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f"[trends] {sport} error: {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
