"""Empirical dataset baselines for Dual-Axis scoring.

Computed once per analyze() run directly from the Dataset (scipy-free):
  - slot_rating_stats    : (league, season, slot) -> (minutes-weighted mean, std)
  - age_mv_curve         : age (18..34) -> smoothed median YoY MV retention ratio
  - age_mv_curve_by_pos  : (pos_bucket, age) -> GK/DEF/MID/ATT-specific MV retention
  - macro_mv_factor      : season -> 1st-season macro MV shock multiplier (e.g. COVID 2019)
  - league_median_fee    : league -> median disclosed permanent paid fee
"""
from __future__ import annotations

import collections
import math
from dataclasses import dataclass, field

import numpy as np

import config
from .dataset import Dataset

MIN_RATING_MINUTES = 450      # >= 5 full matches for stable slot rating distribution
RATING_STD_FLOOR = 0.15       # prevents tiny-sample z-score blow-ups
DEFAULT_SLOT_MEAN = 6.85
DEFAULT_SLOT_STD = 0.30
DEFAULT_LEAGUE_MEDIAN_FEE = 3_000_000.0
MACRO_NEUTRAL_BAND = 0.08     # ignore small +/-8% macro noise; adjust true shocks (COVID ~0.80)
FEE_FLOOR_MEDIAN_SHARE = 0.35 # league-relative implicit cost floor (~35% of league median fee)
FEE_FLOOR_MIN_EUR = 300_000.0
FEE_FLOOR_MAX_EUR = 3_000_000.0

_POS_BUCKET = {
    "GK": "GK",
    "CB": "DEF", "RB": "DEF", "LB": "DEF",
    "MID": "MID",
    "LW": "ATT", "RW": "ATT", "CF": "ATT",
}


def pos_bucket(slot: str | None) -> str:
    return _POS_BUCKET.get(slot or "", "MID")


@dataclass
class Baselines:
    slot_rating_stats: dict[tuple[str, int, str], tuple[float, float]] = field(default_factory=dict)
    age_mv_curve: dict[int, float] = field(default_factory=dict)
    age_mv_curve_by_pos: dict[tuple[str, int], float] = field(default_factory=dict)
    macro_mv_factor: dict[int, float] = field(default_factory=dict)
    league_median_fee: dict[str, float] = field(default_factory=dict)

    def slot_stats(self, league: str, season: int, slot: str,
                   fallback_mean: float | None = None) -> tuple[float, float]:
        st = self.slot_rating_stats.get((league, season, slot))
        if st is not None:
            return st
        return (fallback_mean if fallback_mean is not None else DEFAULT_SLOT_MEAN,
                DEFAULT_SLOT_STD)

    def _age_retention(self, age: int, group: str | None = None) -> float:
        a = min(34, max(18, age))
        if group and self.age_mv_curve_by_pos:
            v = self.age_mv_curve_by_pos.get((pos_bucket(group), a))
            if v is not None:
                return v
        return self.age_mv_curve.get(a, 1.0)

    def expected_mv_factor(self, age_at_entry: int | None, elapsed_years: float,
                           start_season: int, group: str | None = None) -> float:
        """Expected cumulative MV multiplier over `elapsed_years` (may be fractional)
        given entry age, position bucket (GK/DEF/MID/ATT), and macro shock."""
        if elapsed_years <= 0.0:
            return 1.0
        age = age_at_entry if age_at_entry is not None else 24
        n_full = int(math.floor(elapsed_years))
        rem = elapsed_years - n_full
        fac = 1.0
        for k in range(n_full):
            fac *= self._age_retention(age + k, group)
        if rem > 1e-6:
            fac *= self._age_retention(age + n_full, group) ** rem
        fac *= self.macro_mv_factor.get(start_season, 1.0)
        return max(0.12, min(3.0, fac))

    def fee_floor(self, league: str | None) -> float:
        """League-relative cost floor for frees & tiny fees.

        Prevents a fixed €1.5m floor from penalising Eredivisie (€1.0m median) and
        Liga Portugal (€1.39m median) while giving Premier League frees a realistic
        €3.0m wage/sign-on floor. Falls back to config.FEE_FLOOR_EUR when median is unknown."""
        lmed = self.league_median_fee.get(league or "")
        if not lmed or lmed <= 0:
            return config.FEE_FLOOR_EUR
        return round(max(FEE_FLOOR_MIN_EUR, min(FEE_FLOOR_MAX_EUR, FEE_FLOOR_MEDIAN_SHARE * lmed)), 1)

    def ex_ante_weight(self, fee_eur: int | None, fee_known: bool,
                       mv_eur: int | None, league: str) -> float:
        """Ex-ante investment weight: sqrt(cost / league_median_fee), clipped to [0.5, 3.5].

        Fixed strictly BEFORE the player plays a minute (no outcome-conditioned weighting).
        """
        lmed = self.league_median_fee.get(league, DEFAULT_LEAGUE_MEDIAN_FEE)
        if fee_known and fee_eur and fee_eur > 0:
            ref_cost = float(fee_eur)
        elif mv_eur and mv_eur > 0:
            ref_cost = float(mv_eur)
        else:
            ref_cost = 0.0
        if ref_cost <= 0 or lmed <= 0:
            return 0.5
        return round(max(0.5, min(3.5, math.sqrt(ref_cost / max(lmed, 500_000.0)))), 3)


def compute(ds: Dataset) -> Baselines:
    """Estimate all empirical baselines from `ds`."""
    # 1. Per-(league, season, slot) minutes-weighted rating mean & std
    reg_vals: dict[tuple[str, int, str], list[tuple[float, int]]] = collections.defaultdict(list)
    all_vals: dict[tuple[str, int, str], list[tuple[float, int]]] = collections.defaultdict(list)
    for (cid, s), roster in ds.rosters.items():
        lg = ds.club_league.get((cid, s))
        if not lg or (lg, s) not in ds.ratings_index:
            continue
        cname = ds.club_name.get(cid, "")
        for p in roster:
            if p.minutes <= 0:
                continue
            r = ds.rating(lg, s, p.name, cname, minutes=p.minutes)
            if r is None:
                continue
            key = (lg, s, p.group)
            all_vals[key].append((r, p.minutes))
            if p.minutes >= MIN_RATING_MINUTES:
                reg_vals[key].append((r, p.minutes))

    slot_stats: dict[tuple[str, int, str], tuple[float, float]] = {}
    for key, pairs in all_vals.items():
        use = reg_vals.get(key) if len(reg_vals.get(key, [])) >= 5 else pairs
        rs = np.array([x[0] for x in use], float)
        ws = np.array([x[1] for x in use], float)
        wsum = float(ws.sum())
        if wsum <= 0:
            continue
        mu = float((rs * ws).sum() / wsum)
        var = float((ws * (rs - mu) ** 2).sum() / wsum)
        sd = max(RATING_STD_FLOOR, math.sqrt(var))
        slot_stats[key] = (round(mu, 3), round(sd, 3))

    # 2. Macro MV shock per season: median 1st-season end_MV / purchase_MV across arrivals
    #    Catches blanket market cuts like April 2020 COVID (~0.80x) without overfitting noise.
    cohort_mv: dict[int, list[float]] = collections.defaultdict(list)
    for (cid, s, _w), tr in ds.transfers.items():
        mvs = ds.squad_mv.get((cid, s), {})
        if not mvs:
            continue
        for a in tr.get("arrivals", []):
            if a.get("fee", {}).get("loan"):
                continue
            mv_in = a.get("mv_at")
            mv_end = mvs.get(a["pid"])
            if mv_in and mv_end and mv_in >= 500_000:
                cohort_mv[s].append(mv_end / mv_in)
    macro_factor: dict[int, float] = {}
    shock_seasons: set[int] = set()
    for s, ratios in cohort_mv.items():
        if len(ratios) < 30:
            macro_factor[s] = 1.0
            continue
        med = float(np.median(ratios))
        if abs(med - 1.0) >= MACRO_NEUTRAL_BAND:
            macro_factor[s] = round(max(0.70, min(1.25, med)), 3)
            shock_seasons.add(s)
        else:
            macro_factor[s] = 1.0

    # 3. Empirical annual MV retention curve by age (overall + GK/DEF/MID/ATT),
    #    excluding macro-shock seasons.
    age_pairs: dict[int, list[float]] = collections.defaultdict(list)
    pos_age_pairs: dict[tuple[str, int], list[float]] = collections.defaultdict(list)
    for (cid, s), roster in ds.rosters.items():
        if s in shock_seasons:
            continue
        mvs_now = ds.squad_mv.get((cid, s), {})
        mvs_prev = ds.squad_mv.get((cid, s - 1), {})
        if not mvs_now or not mvs_prev:
            continue
        for p in roster:
            if p.age is None:
                continue
            mv_now = mvs_now.get(p.pid)
            mv_prev = mvs_prev.get(p.pid)
            if mv_now and mv_prev and mv_prev >= 1_000_000:
                a_clamped = min(34, max(18, p.age))
                ratio = mv_now / mv_prev
                age_pairs[a_clamped].append(ratio)
                pos_age_pairs[(pos_bucket(p.group), a_clamped)].append(ratio)
    age_curve: dict[int, float] = {}
    for a in range(18, 35):
        vals: list[float] = []
        for da in (-1, 0, 1):
            vals.extend(age_pairs.get(a + da, []))
        age_curve[a] = round(float(np.median(vals)), 3) if len(vals) >= 10 else 1.0

    age_curve_by_pos: dict[tuple[str, int], float] = {}
    for bkt in ("GK", "DEF", "MID", "ATT"):
        for a in range(18, 35):
            vals = []
            for da in (-1, 0, 1):
                vals.extend(pos_age_pairs.get((bkt, a + da), []))
            if len(vals) >= 20:
                age_curve_by_pos[(bkt, a)] = round(float(np.median(vals)), 3)
            else:
                age_curve_by_pos[(bkt, a)] = age_curve[a]

    # 4. Median permanent paid fee per league (for ex-ante weight & league-relative floor)
    lg_fees: dict[str, list[int]] = collections.defaultdict(list)
    for (cid, s, _w), tr in ds.transfers.items():
        lg = ds.club_league.get((cid, s))
        if not lg:
            continue
        for a in tr.get("arrivals", []):
            fee = a.get("fee", {})
            if fee.get("loan"):
                continue
            if fee.get("known") and (fee.get("eur") or 0) > 0:
                lg_fees[lg].append(int(fee["eur"]))
    league_med_fee = {
        lg: float(np.median(v)) for lg, v in lg_fees.items() if v
    }

    return Baselines(
        slot_rating_stats=slot_stats,
        age_mv_curve=age_curve,
        age_mv_curve_by_pos=age_curve_by_pos,
        macro_mv_factor=macro_factor,
        league_median_fee=league_med_fee,
    )
