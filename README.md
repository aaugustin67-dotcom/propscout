# PropScout — NFL player prop research

A personal-use NFL / NBA / NHL player prop research app: hit rates, matchups, line comparison, a ranked "Top Picks" board, a Top 10 by category page and a suggestion tracker.
Static site on GitHub Pages; data refreshed ~3×/day by GitHub Actions. No servers, no paid services, no API keys required.

**Live site:** https://aaugustin67-dotcom.github.io/propscout/

## Features
- **Top Picks (home)** — today's best props ranked by a transparent 0–100 score, with the reasons listed on each card.
- **App availability** — every prop shows which apps post it (★ Dabble first, then Bovada and DraftKings), the Board has an "Any app" filter, and the player page lists the apps carrying each market. When Dabble posts a prop, its line and price are Dabble's: the Board, home Top Picks and NFL Top 10 use Dabble's line, and the home Top Picks sort Dabble props first.
- **Track record** — every refresh records the Top Picks using the page's own score, then grades them once the game is final: record, hit rate, units, ROI and **closing-line value** (did the line move our way after the pick went up?) on the Track record page.
- **Top 10 by category** (`#/top-picks`, on the NFL, NBA and NHL pages) — 8 personal categories with pills grouped by NFL / NBA / NHL plus an All Categories overview. Top 10 per category from today's games; rows show rank, player, team vs opponent, game time, market, Over/Under, Live or Est. Line, projection + edge, score, real book odds (best Over/Under American price at the line), the game's Over/Under money share and bets share, a trend badge (L5/L10 hit rate, usage, injury) and a Track / Played toggle. Est. Lines can be edited in place to re-score. **Edge %** = (projection − line) ÷ line × 100 on the pick side; **Score** = the 0–100 model score; **Game O/U money %** = share of dollars (and % bets = share of tickets) on the game's Over/Under total from Action Network's free public betting feed. Sportsbooks do not publish player-prop money share for free, so that number is the game total, not a prop split. NFL picks are limited to props Dabble posts when Dabble lines are loaded, and use Dabble's line and price (★ Dabble badge). NBA and NHL have no free Dabble feed, so those picks use model lines.
- **Suggestion tracker** (`#/tracker`) — reads `docs/data/suggestions_log.json` plus localStorage additions and overrides, with Export JSON / Import JSON. KPI strip (W-L-P, hit rate, last 7 days, current streak, All Model Suggestions vs My Played Picks), category leaderboard (record, hit %, avg edge, Hot/Cold), rank calibration (#1–#3 vs #4–#10) and a filterable log with manual Hit / Miss / Push / Void buttons.
- **NBA tab** (`nba/`, full page like the NFL and NHL tabs) — ESPN data fills `docs/data/nba/` (points, 2-pointers made, rebounds, assists, PRA/PR/PA, schedules, injuries). Pages: Top Picks, Board, Top 10, Defense vs Pos, Trending, Watchlist, Injuries, Slip, Tracker, Categories and Data, plus player pages with game logs and splits. No Dabble NBA feed and no free NBA player-prop feed are used, so NBA lines are model lines (the .5 line closest to a 50/50 split of the last 10 games) and no book odds are shown. `docs/nba/nba.js` holds the NBA config and overrides next to the shared `docs/app.js`.
- **Props board** — every passing / rushing / receiving / anytime-TD prop on this week's slate. Filter by market, position, game, team, side, hit-rate window & minimum, matchup (soft/neutral/tough D), injuries, book-lines-only. Sort by score, hit rate, cushion, matchup, kickoff.
- **Player page** — market tabs, editable line + alt-line buttons (everything recomputes), Over/Under toggle, bar chart of last 20 games vs line, hit rates L3/L5/L10/season/H2H/home/away, splits (season, home/away, favorite/underdog, vs tough/soft defenses, vs opponent), full game log, teammate-out filter, matchup panel with both teams' injury reports, sportsbook line comparison & line movement.
- **Defense vs Position** — yards/receptions/TDs allowed per game to QB/RB/WR/TE, ranked 1–32, heat-mapped, sortable.
- **Trending** — longest active streaks vs the line, usage trending up/down (last 3 vs season).
- **Watchlist** (★) and **Slip builder** (parlay odds from best prices, naive hit probability, copy to clipboard, plus a **fade grid**: every single-leg fade and every two-leg fade of the slip, each with its own odds, hit rate and copy button). Saved in your browser.
- **Injury report** and **Data status** pages.

## The score
`18% L10 hit rate + 14% L5 + 11% season + 6% head-to-head (season rate if <2 meetings) + 11% cushion (L10 avg vs line) + 30% matchup (opponent's defense-vs-position rank) + 10% category base rate` — matchup is the heaviest input, and key injuries move the score up to ±18.
Players listed Out/Doubtful/IR, players who missed their team's last two games, and games already started are excluded.

## Top 10 by category & the suggestion tracker

`scripts/config.py` is the single source for the 8 categories; running it writes `docs/data/categories.json`, which `docs/app.js` reads. Leak exclusions are built in: **NBA combo overs (PRA/PR/PA)** and **NBA assists** are always filtered out of the Top 10 pool and the page.

| Category | Sport | Market | Positions | Direction |
|---|---|---|---|---|
| `nfl_passing_yds` | NFL | Passing Yards | QB | Over |
| `nfl_rb_te_rec` | NFL | Receiving Yards | RB/TE | Over |
| `nfl_wr_rec` | NFL | Receiving Yards | WR | Over |
| `nba_2pt_made` | NBA | 2-Pointers Made (FGM − 3PM) | All | Over |
| `nba_points` | NBA | Points | All | Over |
| `nba_combo_unders` | NBA | PRA/PR/PA | All | Under |
| `nhl_sog` | NHL | Shots on Goal | F/D | Over + Under (strongest-edge side is picked and flagged per player) |
| `nhl_assists` | NHL | Assists | F/D | Over |

**Score (0–100)** for the Top 10 = `0.40 × projectionGapPct + 0.30 × recentHitRate + 0.20 × matchupScore + 0.10 × lineValueVsMarket`, with the remaining weights re-normalized when a metric is missing. Each metric is scaled to 0–1. Projection = recency-weighted average of the last 10 games (each older game ×0.85) × `1 + 0.15 × (matchup − 0.5)`. When no live prop line is loaded, the line is the player's **L10 median** rounded to the nearest 0.5 and marked **Est. Line** (`lineSource: "est"`); live book lines are marked **Live Line** (`lineSource: "live"`). Props Dabble posts use Dabble's line and are tagged `dabble` (shown as ★ Dabble); NFL picks only come from props Dabble posts. Edit the line on any card to re-score it in the browser with the same math as the Python script.

**Pieces:**
- `scripts/build_nba.py` — free NBA builder using ESPN's public scoreboard and summary endpoints (`site.api.espn.com`, falling back to `site.web.api.espn.com`): final box scores → points, 2PT made (FGM − 3PM), rebounds, assists, PRA/PR/PA, schedules and injuries; writes `docs/data/nba/{stats,games,injuries,props,status,trends}.json` in the same shape as `docs/data/nhl/`.
- `scripts/build_trends.py` + `scripts/recent_form.py` — L5/L10 averages, medians, estimated line and Over/Under hit rates for NBA and NHL (`docs/data/nba/trends.json`, `docs/data/nhl/trends.json`).
- `scripts/fetch_slates.py` — builds today's Top 10 per category into `docs/data/top_picks.json` and appends new PENDING rows to `docs/data/suggestions_log.json` (deduped by id, so re-runs on the same day do not duplicate rows; PENDING rows are refreshed from the current pick, for example when Dabble's line arrives).
- `scripts/grade_suggestions.py` — grades PENDING rows from final box scores: NBA 2PT Made = FGM − 3PM and PRA/PR/PA from PTS/REB/AST (ESPN summary), NHL SOG and Assists (NHL boxscore), NFL passing/receiving yards (nflverse). Sets `status` (HIT / MISS / PUSH / VOID), `actualValue` and `gradedAt`.
- `docs/data/suggestions_log.json` fields: `id, date, sport, categoryId, rank, player, team, opponent, market, direction, line, projection, edgePct, score, status, actualValue, gradedAt, userPlayed` (plus display fields such as `marketKey`, `lineSource`, `eventId`, `playerId`, `trend`, `note`, `odds`, `gameTotal`).
- **Market data in `top_picks.json`**: `odds` = best Over/Under American odds at the pick's line from the free book quotes in `props.json` (`{line, over:{odds,book}, under:{odds,book}, books:[{book,over,under}]}`); `null` for Est. lines. `gameTotal` = the game's total Over/Under from Action Network's free public betting feed (`{line, over:{odds,moneyPct,betsPct}, under:{...}, numBets, source}`); player-prop money splits are not published free, so the UI labels this as the game total. Both refresh on every `fetch_slates.py` run.
- **Tracker** (`#/tracker`): server rows + localStorage additions (`ps_shared_tr_local`) and overrides (`ps_shared_tr_ov`). Export JSON downloads `propscout_tracker_<date>.json`; Import JSON merges an export or a suggestions array. Manual grades are stored as local overrides.

## Data sources (all free)
| Data | Source | Key? |
|---|---|---|
| Weekly player stats 2024–current | [nflverse-data](https://github.com/nflverse/nflverse-data) `stats_player_week_<season>.csv` | No |
| NBA box scores, schedules, injuries | ESPN public NBA API (`scoreboard`, `summary?event=`, `teams`, `schedule`, `injuries`) | No |
| NHL box scores, schedules, game logs | NHL public API (`api-web.nhle.com/v1`) | No |
| Schedule, spreads/totals | [nflverse/nfldata games.csv](https://github.com/nflverse/nfldata) | No |
| Injuries | ESPN public injuries feed | No |
| Player prop lines (default) | [Bovada](https://www.bovada.lv/sports/football/nfl) public NFL prop feed — one JSON request per refresh, no key | No |
| Second book | DraftKings public sportsbook API (scraped; browser TLS via `curl_cffi`, installed in CI) | No |
| Dabble lines (your main app) | [Dabble](https://dabble.com.au)'s public sportsbook frontend API — one request covers the whole NFL competition, no key, no credits | No |
| Our own picks + results | `docs/data/picks.json`, graded from nflverse stats and `line_history.json` | No |
| Extra books' prop lines (DraftKings, FanDuel, BetMGM…) | [The Odds API](https://the-odds-api.com) free tier, 500 credits/month | Optional – `ODDS_API_KEY` |
| Game total Over/Under odds, % money and % bets | [Action Network public betting feed](https://www.actionnetwork.com/public-betting) — `api.actionnetwork.com/web/v2/scoreboard/publicbetting/{nfl,nba,nhl}?bookIds=15&periods=event` (consensus book 15), fetched by `fetch_slates.py` | No |

Without the odds key the app still shows **real sportsbook lines**: every refresh scrapes Bovada's public NFL prop feed once (no signup, no credits, no rate-limit budget) for passing yards, passing TDs, completions, rushing yards, receiving yards, receptions and anytime TD, keeping each player's least-vig (main) line, plus **DraftKings**' public prop board as a second book so the consensus line and no-vig fair odds have two independent sources (DraftKings needs `pip install curl_cffi`; without it the build quietly falls back to Bovada only). **Dabble** — the app the board is tuned for — comes straight from its own sportsbook frontend API: its mobile API refuses non-browser clients, but one browser-like request returned all 14 games and 622 player props (passing yards/TDs/completions, rushing and receiving yards, receptions, anytime TD), so your primary app's numbers are loaded too. When Dabble posts a player prop, its line and price are the ones shown on the Board, the home Top Picks and the NFL Top 10 (tagged ★ Dabble). Only when a slate has no props posted yet does it fall back to **model lines** (the .5 line closest to a 50/50 split of the last 10 games).

### Adding more books (optional – The Odds API key)
1. Sign up for the free Starter plan at https://the-odds-api.com/#get-access — the key is emailed to you.
2. In this repo: **Settings → Secrets and variables → Actions → New repository secret**, name `ODDS_API_KEY`, paste the key.
3. **Actions → Refresh data & deploy → Run workflow** (or wait for the next scheduled run).

Budget guard: each game's props (7 markets, ~7 credits) are fetched **once**, ~30 h before kickoff, and fetching stops if fewer than 30 credits remain — about 450 credits/month in season. Tunable via env vars `ODDS_WINDOW_HOURS`, `ODDS_FETCHES_PER_EVENT`, `ODDS_MIN_REMAINING` and `ODDS_REGIONS` (default `us`) in the workflow (raise fetches per event only on a paid plan). `us_dfs` is no longer requested: it only existed to reach Dabble through The Odds API and doubles the credits per event.

## Optional Discord alerts
Add a repo secret `DISCORD_WEBHOOK_URL` (Discord → channel settings → Integrations → Webhooks) to get a message whenever new sportsbook lines are loaded, and — more usefully — **when a book that normally posts lines returns none**. That check is `book_health()` in `scripts/build_data.py`: every refresh compares each book's line count for the slate against the previous run (both appear in the Data status log), so a broken scraper fails loudly instead of quietly leaving you with fewer books or model lines.

The site also shows a red banner once the data is more than 8 hours old, so a run of failed refreshes is visible without opening anything.

## Refresh schedule
`.github/workflows/refresh.yml` runs at 12:00, 18:00 and 23:00 UTC (≈7 AM, 1 PM, 6 PM Eastern), commits `docs/data/*.json`, and redeploys Pages. Each run unit-tests first, then builds (Node scores the Top Picks with `docs/app.js` itself, so the ledger can never drift from what the home page ranks), grades pending suggestions, builds today's Top 10 by category, then commits and deploys. Run it any time from the Actions tab.

`.github/workflows/update-propscout.yml` grades PENDING suggestions every day at **11:00 UTC (6:00 AM EST / 7:00 AM EDT)**, commits `docs/data/suggestions_log.json` back to `main`, and redeploys Pages. Both workflows share one concurrency group, so their data commits and Pages deploys never race.

## GitHub setup checklist
- **Settings → Actions → General → Workflow permissions**: choose **Read and write permissions** so the workflows can commit data back to `main`.
- **Settings → Pages**: Source = **GitHub Actions** (both workflows deploy the `docs/` folder).
- No new secrets are needed: NBA, NHL and NFL data use free public endpoints with no API key. `ODDS_API_KEY` remains optional for extra book lines.

Data files are fetched without a cache-busting query string, so repeat visits and the installed app revalidate with a `304` instead of re-downloading ~2 MB of JSON every ten minutes; the service worker (`docs/sw.js`) serves the app shell from cache and the data network-first with an offline fallback, so the site installs to a phone home screen.

## Local development
```bash
python3 scripts/build_data.py          # NFL: writes docs/data/*.json (set ODDS_API_KEY to include lines)
python3 scripts/build_nhl.py           # NHL: writes docs/data/nhl/*.json
python3 scripts/build_nba.py           # NBA: writes docs/data/nba/*.json (free ESPN endpoints)
python3 scripts/build_trends.py        # NBA + NHL L5/L10 trends
python3 scripts/fetch_slates.py        # Top 10 per category + append PENDING rows
python3 scripts/grade_suggestions.py   # grade PENDING suggestions (--dry-run to preview)
python3 scripts/config.py              # write docs/data/categories.json from scripts/config.py
python -m pytest -q tests              # parser / grading / pick-ledger tests
node scripts/picks.js docs/data        # the Top Picks this refresh would record
cd docs && python3 -m http.server 8000 # open http://localhost:8000
```

_For personal research only. Not betting advice._
