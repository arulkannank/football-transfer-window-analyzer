"""Configuration: leagues, seasons, scoring weights, thresholds.

Edit LEAGUES to change which competitions are scraped. Transfermarkt competition
codes are in the URL: transfermarkt.com/<slug>/startseite/wettbewerb/<CODE>
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class League:
    code: str          # Transfermarkt competition code, e.g. "GB1"
    name: str
    country: str
    slug: str          # URL slug for the competition page
    matches: int       # typical league matches per season (minutes denominator)
    sofa_tournament_id: int | None = None  # SofaScore uniqueTournament id (for ratings)


# Top-7 by UEFA coefficient. Add more League(...) rows here to widen scope;
# the BE1/TR1/SC1 entries from the wider list can be re-added the same way.
LEAGUES: list[League] = [
    League("GB1", "Premier League", "England",     "premier-league", 38, 17),
    League("ES1", "LaLiga",         "Spain",       "laliga",         38, 8),
    League("IT1", "Serie A",        "Italy",       "serie-a",        38, 23),
    League("L1",  "Bundesliga",     "Germany",     "bundesliga",     34, 35),
    League("FR1", "Ligue 1",        "France",      "ligue-1",        34, 34),
    League("PO1", "Liga Portugal",  "Portugal",    "liga-portugal",  34, 238),
    League("NL1", "Eredivisie",     "Netherlands", "eredivisie",     34, 37),
]

LEAGUES_BY_CODE = {lg.code: lg for lg in LEAGUES}

# Full coverage 2019/20 .. 2025/26. 2019 means the 2019/20 season.
# Problem-detection for a given window needs the PRIOR season's squad as baseline,
# so we additionally scrape 2018/19 squads/values as a baseline (BASELINE_SEASON).
# NOTE: 2019/20 (and 2020/21 Eredivisie) were COVID-disrupted / curtailed; the
# minutes denominator is therefore derived from each club's ACTUAL league matches
# played that season (from the league table) rather than the fixed `matches` field,
# which is kept only as a fallback. Ligue 1 also shrank 20->18 clubs from 2023/24.
SEASONS: list[int] = list(range(2019, 2026))  # 2019/20 .. 2025/26
BASELINE_SEASON: int = 2018                    # prior-year baseline for 2019/20 windows

WINDOWS = ("summer", "winter")


# ----- position slots (fine-grained, formation-based) -----
# Problems and league rating baselines are diagnosed per *slot*, not per broad
# line, so e.g. a weak RW isn't masked by a strong LW (same logic as LB/RB).
# Standard XI (4-3-3):
#   GK 1 · RB 1 · LB 1 · CB 2 · MID 3 · LW 1 · RW 1 · CF 1  (= 11)
POSITION_SLOTS = {
    "Goalkeeper": "GK",
    "Right-Back": "RB",
    "Left-Back": "LB",
    "Centre-Back": "CB", "Defender": "CB",
    "Defensive Midfield": "MID", "Central Midfield": "MID",
    "Attacking Midfield": "MID", "Midfielder": "MID",
    "Left Winger": "LW", "Left Midfield": "LW",
    "Right Winger": "RW", "Right Midfield": "RW",
    "Centre-Forward": "CF", "Second Striker": "CF", "Forward": "CF", "Attack": "CF",
}

SLOTS = ("GK", "RB", "LB", "CB", "MID", "LW", "RW", "CF")
SLOT_REQUIRED = {"GK": 1, "RB": 1, "LB": 1, "CB": 2, "MID": 3, "LW": 1, "RW": 1, "CF": 1}
SLOT_NAMES = {
    "GK": "Goalkeeper", "RB": "Right-back", "LB": "Left-back", "CB": "Centre-back",
    "MID": "Midfield", "LW": "Left winger", "RW": "Right winger", "CF": "Centre-forward",
}

# Canonical European formations (each sums to 11 starters; wing-backs map to RB/LB in TM).
# Problem detection infers each club's actual formation from prior-season minutes so
# 3-at-the-back clubs (Inter, Atalanta, Leverkusen) aren't penalised for lacking LW/RW.
FORMATIONS: dict[str, dict[str, int]] = {
    "4-3-3":   {"GK": 1, "RB": 1, "LB": 1, "CB": 2, "MID": 3, "LW": 1, "RW": 1, "CF": 1},
    "4-4-2":   {"GK": 1, "RB": 1, "LB": 1, "CB": 2, "MID": 2, "LW": 1, "RW": 1, "CF": 2},
    "4-3-1-2": {"GK": 1, "RB": 1, "LB": 1, "CB": 2, "MID": 4, "LW": 0, "RW": 0, "CF": 2},
    "3-5-2":   {"GK": 1, "RB": 1, "LB": 1, "CB": 3, "MID": 3, "LW": 0, "RW": 0, "CF": 2},
    "3-4-2-1": {"GK": 1, "RB": 1, "LB": 1, "CB": 3, "MID": 4, "LW": 0, "RW": 0, "CF": 1},
}


# Transfermarkt occasionally records a stale/odd MAIN position for a player that
# every TM page then repeats (e.g. Matheus Nunes is logged as "Right-Back" though
# he is a central midfielder). Override such cases by player id -> correct position.
POSITION_OVERRIDES: dict[str, str] = {
    "601883": "Defensive Midfield",   # Matheus Nunes (TM main pos = Right-Back)
}


def to_slot(position: str) -> str:
    if not position:
        return "MID"
    if position in POSITION_SLOTS:
        return POSITION_SLOTS[position]
    p = position.lower()
    if "keep" in p or "goal" in p:
        return "GK"
    if "right-back" in p or "right back" in p:
        return "RB"
    if "left-back" in p or "left back" in p:
        return "LB"
    if "back" in p or "defen" in p:
        return "CB"
    if "left winger" in p or "left midfield" in p or "left wing" in p:
        return "LW"
    if "right winger" in p or "right midfield" in p or "right wing" in p:
        return "RW"
    if "wing" in p:
        return "LW"   # generic "winger" fallback
    if "forward" in p or "strik" in p or "attack" in p:
        return "CF"
    return "MID"


# Broad line, for any display/aggregation that wants the old grouping.
_SLOT_LINE = {"GK": "GK", "RB": "DEF", "LB": "DEF", "CB": "DEF",
              "MID": "MID", "LW": "FWD", "RW": "FWD", "CF": "FWD"}


def to_group(position: str) -> str:
    return _SLOT_LINE[to_slot(position)]


# ----- Dual-Axis composite weights -----
# Each signing is scored independently on:
#   1. Sporting Impact (0..10, fee-blind): availability x within-league/slot z-score quality
#   2. Financial ROI   (0..10, zero minutes): purchase efficiency + age/macro-adjusted asset return
# Composite blends both orthogonal axes; Window Grade separately blends Composite + Strategy.
COMPOSITE_SPORTING_WEIGHT = 0.60
COMPOSITE_FINANCIAL_WEIGHT = 0.40

# ----- window-level strategy grade -----
# Window recruitment rating stays pure (no chronic subtraction); window_grade
# blends recruitment composite with formation-aware problem resolution.
META_RECRUITMENT_WEIGHT = 0.75
META_PROBLEM_WEIGHT = 0.25

# ----- problem-detection thresholds -----
# A position group is flagged a problem if fewer than the inferred formation's
# required players reached this share of available minutes last season.
STARTER_MINUTES_SHARE = 0.65      # 65% of league minutes ~= a regular starter
# Corroborating signals raise severity:
DECLINING_VALUE_PCT = -0.10       # group lost >10% market value YoY
LOW_RATING_THRESHOLD = 6.70       # slot avg SofaScore rating below this

# ----- chronic tracking (affects problem_resolution / window_grade only) -----
CHRONIC_WINDOW_THRESHOLD = 2
PENALTY_PER_CHRONIC_POSITION = 15.0  # points off problem-resolution sub-score per chronic slot

# ----- normalization knobs -----
FEE_FLOOR_EUR = 1_500_000.0    # implicit wage/sign-on cost floor for frees & tiny fees
