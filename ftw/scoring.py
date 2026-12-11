"""Dual-Axis per-transfer scoring engine (strictly monotonic, 0..10).

Every permanent signing is scored on ONE unified continuous scale across two
orthogonal axes:

  Axis 1 — Sporting Impact (0..10, fee-blind):
    Measures on-pitch contribution across the player's spell at the club:
      availability  : all-comp (or league) minutes / injury-adjusted available minutes
                      using exact transfer dates & date-bounded injury intervals
      quality       : minutes-shrunk within-(league, season, slot) SofaScore z-score
      season score  : 10 * (AVAIL_WEIGHT * avail + (1 - AVAIL_WEIGHT) * avail^0.75 * quality)
    Prime-age mid-spell flop-dump loan-outs count as reduced-weight 0.0 seasons;
    youth development loans (age <= 21) and club relegation gaps are never penalised.
    Sub-season spells (< 1.0 full season elapsed, e.g. Jan 2026 arrivals) receive
    gentle EB shrinkage to prevent 4-month hot streaks from dominating all-time lists;
    cumulative_impact (WAR-like elite-starter season equivalents) is tracked alongside.

  Axis 2 — Pure Financial ROI (0..10, zero minutes coupling):
    Measures balance-sheet & transfer-market value creation adjusted for
    position-specific age-depreciation curves (GK/DEF/MID/ATT), elapsed calendar
    years, macro MV shocks (COVID 2019/20), league-relative cost floor, and
    contract-amortised Bosman free exits:
      asset_return  (50%): end value vs age-expected book cost (known fees only)
      mv_trajectory (30%): end value vs age-expected MV from entry
      purchase_eff  (20%): purchase fee vs MV at signing (frees = 0.85)
    Unknown-fee signings never double-count mv_trajectory into asset_return,
    receive mild shrinkage toward 5.0, and carry lower Financial weight (25%)
    in the Composite.

  Composite (overall_rating, 0..10):
    COMPOSITE_SPORTING_WEIGHT * sporting + (1 - COMPOSITE_SPORTING_WEIGHT) * financial
    (uses 75/25 when fee is unknown; falls back to sporting if financial is None).

  Aggregation weight:
    Purely ex-ante investment weight sqrt(cost / league_median_fee) clipped to
    [0.5, 3.5] — no outcome-conditioned longevity or value multipliers.
"""
from __future__ import annotations

import datetime as _dt
import math

import config
from .baselines import Baselines
from .dataset import Dataset
from .models import Signing

# Tunable knobs (exposed as module attributes for sensitivity & ablation tests)
MINUTES_FULL = 0.85               # 85% of league minutes = full availability (league-only fallback)
ALLCOMP_MINUTES_FULL = 0.75       # 75% of all-comp minutes = full availability (accounts for cup rest)
INJURY_RELIEF = 0.50              # 50% denominator relief for date-bounded injury-missed games
INJURY_AVAIL_FLOOR = 0.50         # never shrink denominator below 50% (blocks 1-game fit inflation)
INJURY_SEASON_WEIGHT_FLOOR = 0.25 # min spell-average weight for an injury-wiped season (e.g. ACL year)
SPORTING_AVAIL_WEIGHT = 0.45      # share of Sporting from raw availability vs quality*avail
QUALITY_Z_FLOOR = -2.0            # z-score mapped to 0.0 quality
QUALITY_Z_SPAN = 3.5              # z-score span (-2.0 .. +1.5 -> 0.0 .. 1.0)
RATING_SHRINK_MINS = 450.0        # minutes pseudo-sample shrinking small-sample rating z toward 0
FLOP_LOAN_WEIGHT = 0.50           # weight of a prime-age flop-dump loan-out season (0.0 sporting)
FLOP_LOAN_MIN_AGE = 22            # players <= 21 on loan are treated as development loans (0 penalty)
SUBSEASON_PRIOR_STRENGTH = 0.35   # gentle EB pull for sub-season (<1.0 yr) censored spells
SUBSEASON_PRIOR_MEAN = 4.6        # neutral sporting prior for sub-season stabilization
BOSMAN_AMORT_YEARS = 5.0          # standard UEFA contract amortization horizon (years)
BOSMAN_MAX_CREDIT = 0.80          # max recovery credit on fully-amortised Bosman exit (<1.0 preserves resale edge)
FREE_MV_COST_SHARE = 0.55         # implicit sign-on/wage cost floor for €0 free transfers (55% of MV)
UNKNOWN_FEE_FIN_WEIGHT = 0.25     # Financial share in Composite when purchase fee is undisclosed
EFF_SPAN = 0.80                   # +/-40% discount/premium vs MV -> 1.0 / 0.0
FREE_EFF_SCORE = 0.85             # purchase efficiency credit for a free signing
LOG2_SPAN = 3.0                   # +/-1.5 doublings (~2.83x vs 0.35x expected) -> 1.0 / 0.0
COMPOSITE_SPORTING_WEIGHT = config.COMPOSITE_SPORTING_WEIGHT
WINTER_AVAILABLE_FRACTION = 0.50
SUCCESS_MINUTES_SHARE = 0.40      # descriptive count of regular seasons
MATURE_HORIZON_SEASONS = 2        # seasons <= last_season - 2 are mature (>=3 seasons observed)


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _avail_frac(share: float, *, full_bar: float | None = None) -> float:
    bar = MINUTES_FULL if full_bar is None else full_bar
    return _clip01(share / bar) if bar > 0 else 0.0


def _quality_frac(z: float | None) -> float | None:
    if z is None:
        return None
    return _clip01((z - QUALITY_Z_FLOOR) / QUALITY_Z_SPAN)


def _shrink_z(z: float | None, minutes: int) -> float | None:
    """Empirical-Bayes minutes shrinkage on per-season SofaScore z-score."""
    if z is None:
        return None
    if RATING_SHRINK_MINS <= 0:
        return z
    m = max(0.0, float(minutes))
    return z * (m / (m + RATING_SHRINK_MINS)) if m > 0 else 0.0


def _season_sporting(avail: float, quality: float | None) -> float:
    """Single-season Sporting Impact in [0, 10], strictly monotonic in avail & quality."""
    if avail <= 0.0:
        return 0.0
    q = quality if quality is not None else 0.50
    w_a = SPORTING_AVAIL_WEIGHT
    return 10.0 * (w_a * avail + (1.0 - w_a) * (avail ** 0.75) * q)


def _purchase_eff_unit(fee_eur: int | None, fee_known: bool, is_free: bool,
                       mv_at: int | None) -> float | None:
    """Purchase efficiency in [0, 1] (0.5 = paid MV, 1.0 = >=40% discount, 0.0 = >=40% overpay)."""
    if mv_at is None or mv_at <= 0:
        return None
    if is_free or (fee_known and fee_eur == 0):
        return FREE_EFF_SCORE
    if not fee_known or fee_eur is None:
        return None
    disc = (mv_at - fee_eur) / mv_at
    return _clip01(0.5 + disc / EFF_SPAN)


def _log_ratio_unit(actual: float | None, expected: float | None) -> float | None:
    """Symmetric log2 ratio in [0, 1]: actual == expected -> 0.5."""
    if actual is None or expected is None or expected <= 0:
        return None
    if actual <= 0:
        return 0.0
    lr = math.log2(max(0.125, actual / expected))
    return _clip01(0.5 + lr / LOG2_SPAN)


def _spell_seasons(ds: Dataset, signing: Signing, start_season: int,
                   max_season: int) -> list[int]:
    """Seasons the player was actually in the club's squad, from entry to exit."""
    seasons = [s for s in range(start_season, max_season + 1)
               if ds.player_in_roster(signing.pid, signing.club_id, s)]
    return seasons or [start_season]


def _evaluate_sporting_seasons(
    ds: Dataset, signing: Signing, bl: Baselines,
    seasons: list[int], start_season: int, start_window: str,
    departed: bool, dep: dict | None,
) -> tuple[list[dict], list[float], list[float], list[float], list[float], list[float], int, int, bool]:
    """Evaluate per-season Sporting Impact across `seasons` (shared by permanent & loan tracks)."""
    club = signing.club_id
    name = signing.name
    club_name = ds.club_name.get(club, "")

    sport_seasons: list[float] = []
    sport_unadj_seasons: list[float] = []
    season_weights: list[float] = []
    avail_list: list[float] = []
    z_list: list[float] = []
    evals: list[dict] = []
    tot_inj_games = 0
    tot_inj_days = 0
    any_allcomp = False

    for s in seasons:
        league = ds.club_league.get((club, s)) or signing.league
        mins, full_avail, used_ac = ds.effective_minutes_and_avail(signing.pid, club, s, league)
        any_allcomp = any_allcomp or used_ac
        full_bar = ALLCOMP_MINUTES_FULL if used_ac else MINUTES_FULL

        # Exact transfer-date pro-rating & date bounds for arrival/exit seasons
        frac_in = 1.0
        period_start: _dt.date | None = None
        if s == start_season:
            arr_date = ds.transfer_date(signing.pid, club, start_season, direction="in")
            if arr_date is not None:
                frac_in = ds.season_fraction_for_date(arr_date, s, is_arrival=True, fallback_window=start_window)
                if start_window == "winter" or arr_date > _dt.date(s, 8, 25):
                    period_start = arr_date
            elif start_window == "winter":
                frac_in = WINTER_AVAILABLE_FRACTION
                period_start = _dt.date(s + 1, 1, 15)

        frac_out = 1.0
        period_end: _dt.date | None = None
        if departed and dep and dep.get("window") == "winter" and s == dep.get("season"):
            dep_date = ds.transfer_date(signing.pid, club, s, direction="out")
            if dep_date is not None:
                frac_out = ds.season_fraction_for_date(dep_date, s, is_arrival=False, fallback_window="winter")
                period_end = dep_date
            else:
                frac_out = WINTER_AVAILABLE_FRACTION
                period_end = _dt.date(s + 1, 1, 15)

        if frac_in < 1.0 and frac_out < 1.0:
            period_frac = max(0.15, frac_out - (1.0 - frac_in))
        else:
            period_frac = frac_in * frac_out

        raw_avail = full_avail * period_frac

        # Date-bounded injury lookup (eliminates winter cross-club contamination!)
        inj = ds.injury_info_for_period(
            signing.pid, s, start_date=period_start, end_date=period_end, period_frac=period_frac
        )
        games_missed = int(inj.get("games_missed") or 0)
        days_inj = int(inj.get("days") or 0)
        tot_inj_games += games_missed
        tot_inj_days += days_inj

        inj_mins = min(raw_avail, games_missed * 90.0) if (games_missed > 0 and raw_avail > 0) else 0.0
        fit_frac = max(0.0, 1.0 - (inj_mins / raw_avail)) if raw_avail > 0 else 1.0
        adj_avail = max(INJURY_AVAIL_FLOOR * raw_avail, raw_avail - INJURY_RELIEF * inj_mins) if raw_avail > 0 else 0.0
        s_weight = max(INJURY_SEASON_WEIGHT_FLOOR, fit_frac) if INJURY_RELIEF > 0 else 1.0

        raw_share = (mins / raw_avail) if raw_avail else 0.0
        adj_share = (mins / adj_avail) if adj_avail else 0.0
        afrac_raw = _avail_frac(raw_share, full_bar=full_bar)
        afrac = _avail_frac(adj_share, full_bar=full_bar)

        # SofaScore lookup (league minutes for disambiguation) + minutes-shrunk z-score
        lg_mins = ds.minutes_at(signing.pid, club, s) or 0
        player_r = ds.rating(league, s, name, club_name, minutes=lg_mins)
        fallback_mu = ds.pos_avg_rating(league, s, signing.group)
        mu, sd = bl.slot_stats(league, s, signing.group, fallback_mean=fallback_mu)
        z_raw = ((player_r - mu) / sd) if (player_r is not None and sd > 0) else None
        z = _shrink_z(z_raw, lg_mins if lg_mins > 0 else mins)
        qfrac = _quality_frac(z)
        s_sport = _season_sporting(afrac, qfrac)
        s_sport_unadj = _season_sporting(afrac_raw, qfrac)

        avail_list.append(afrac)
        if z is not None:
            z_list.append(z)
        sport_seasons.append(s_sport)
        sport_unadj_seasons.append(s_sport_unadj)
        season_weights.append(s_weight)

        mv_end = ds.mv_in_season(signing.pid, club, s)
        mv_ref = signing.mv_at_entry or signing.mv_at_purchase
        mv_ratio = (mv_end / mv_ref) if (mv_end and mv_ref) else None

        evals.append({
            "season": s, "minutes": mins, "available": round(raw_avail, 1),
            "adj_available": round(adj_avail, 1),
            "used_allcomp": used_ac,
            "date_fraction": round(period_frac, 3),
            "games_missed_injury": games_missed,
            "days_injured": days_inj,
            "fit_fraction": round(fit_frac, 3),
            "minutes_share": round(raw_share, 3),
            "adj_minutes_share": round(adj_share, 3),
            "avail_frac": round(afrac, 3),
            "player_rating": player_r, "league_pos_rating": mu,
            "rating_z": (round(z, 2) if z is not None else None),
            "season_sporting": round(s_sport, 2),
            "season_sporting_unadj": round(s_sport_unadj, 2),
            "mv_end_of_season": mv_end,
            "mv_ratio": (round(mv_ratio, 2) if mv_ratio else None),
        })

    return (evals, sport_seasons, sport_unadj_seasons, season_weights,
            avail_list, z_list, tot_inj_games, tot_inj_days, any_allcomp)


def score_signing(ds: Dataset, signing: Signing, last_season: int,
                  baselines: Baselines | None = None,
                  as_of_season: int | None = None) -> None:
    """Score permanent `signing` in-place on Dual-Axis (Sporting + Pure Financial + Composite).

    When `as_of_season` is given, strictly truncates ALL information (seasons evaluated,
    departures/sales, market values) to seasons <= `as_of_season` so out-of-time
    validity tests have zero future leakage."""
    bl = baselines or Baselines()
    club = signing.club_id
    eff_last = min(last_season, as_of_season) if as_of_season is not None else last_season

    start_season = signing.spell_start_season if signing.spell_start_season is not None else signing.season
    start_window = signing.spell_start_window or signing.window

    # Permanent departure after arrival (including same-window paid buy-and-flip resales).
    dep = ds.departure_of(
        signing.pid, club, signing.season,
        after_window=signing.window, from_club_id=signing.from_club_id,
    )
    if dep is not None and as_of_season is not None and dep["season"] > as_of_season:
        dep = None
    departed = dep is not None
    sold = bool(
        departed
        and dep.get("to_club_id") is not None
        and dep.get("to_club_id") not in ds.NON_SALE_CLUB_IDS
    )
    sale = dep if sold else None
    is_same_window_flip = bool(
        sold and dep["season"] == signing.season and dep["window"] == signing.window
    )

    if departed:
        max_season = dep["season"] - (1 if dep["window"] == "summer" else 0)
    else:
        max_season = eff_last
    if as_of_season is not None:
        max_season = min(max_season, as_of_season)

    # Same-window buy-and-flip where player wasn't stitched from an earlier loan
    # (e.g. Luka Jović bought by Frankfurt from Benfica & flipped to Real Madrid in 2019 summer,
    # having played 2018/19 on loan before the 2019 transfer window range).
    if is_same_window_flip and max_season < start_season:
        if ds.player_in_roster(signing.pid, club, start_season - 1):
            seasons = [start_season - 1]
        elif ds.player_in_roster(signing.pid, club, start_season):
            seasons = [start_season]
        else:
            seasons = [start_season]
    else:
        seasons = _spell_seasons(ds, signing, start_season, max_season)

    # ---- Axis 1: Sporting Impact (fee-blind, all-comp & date-bounded injury-aware) ----
    (evals, sport_seasons, sport_unadj_seasons, season_weights,
     avail_list, z_list, tot_inj_games, tot_inj_days, any_allcomp) = _evaluate_sporting_seasons(
        ds, signing, bl, seasons, start_season, start_window, departed, dep
    )

    # Identify mid-spell / pre-sale loan-out seasons (while club was still in tracked top-7)
    present_set = set(seasons)
    upper_bound = max_season if departed else eff_last
    loan_out_seasons = 0
    if upper_bound >= start_season and not is_same_window_flip:
        for yr in range(start_season, upper_bound + 1):
            if yr not in present_set and (club, yr) in ds.rosters:
                loan_out_seasons += 1

    # Spell status classification (explicitly surfaces relegation censoring & loan-outs)
    if sold:
        spell_status = "sold"
    elif departed:
        spell_status = "released"
    elif (club, eff_last) not in ds.rosters and max(seasons) < eff_last:
        spell_status = "relegated"
    elif max(seasons) < eff_last:
        spell_status = "loaned_out"
    else:
        spell_status = "active"

    # Entry age (back-adjusted if stitched from prior loan)
    age_entry = signing.age_at_signing
    if age_entry is not None and start_season < signing.season:
        age_entry = max(17, age_entry - (signing.season - start_season))

    # Prime-age paid flop-dump loan-out adjustment:
    # Young prospects (<=21) loaned out to develop are NOT penalised; prime-age paid signings
    # (>=22, fee >= 50% of league median or >=€5m) loaned out while club stayed in top-flight
    # add FLOP_LOAN_WEIGHT of 0.0 sporting per wasted season.
    total_fee = signing.fee_eur if (signing.fee_known and signing.fee_eur is not None) else None
    lmed = bl.league_median_fee.get(signing.league, 3_000_000.0)
    is_prime_paid = bool(
        (age_entry is None or age_entry >= FLOP_LOAN_MIN_AGE)
        and total_fee is not None
        and total_fee >= max(2_000_000.0, 0.5 * lmed)
    )
    flop_loan_w = (loan_out_seasons * FLOP_LOAN_WEIGHT) if (loan_out_seasons > 0 and is_prime_paid and FLOP_LOAN_WEIGHT > 0) else 0.0

    signing.season_evals = evals
    w_tot = sum(season_weights) + flop_loan_w
    raw_sport_avg = (sum(v * w for v, w in zip(sport_seasons, season_weights)) / w_tot
                     if w_tot > 0 else 0.0)
    # Exact counterfactual Sporting with INJURY_RELIEF = 0 (same flop_loan_w & sub-season pull
    # so `sporting_rating - sporting_raw_unadjusted` isolates PURE injury relief!).
    w_tot_unadj = float(len(sport_unadj_seasons)) + flop_loan_w
    raw_unadj_avg = (sum(sport_unadj_seasons) / w_tot_unadj if w_tot_unadj > 0 else 0.0)

    # Gentle sub-season (< 1.0 full season elapsed) EB stabilization so a 4-month
    # winter 2025/26 hot streak doesn't outrank 6-year cornerstones, without lifting 0-min flops.
    tot_period_frac = sum(e["date_fraction"] for e in evals)
    if 0.0 < tot_period_frac < 1.0 and SUBSEASON_PRIOR_STRENGTH > 0:
        prior_w = (1.0 - tot_period_frac) * SUBSEASON_PRIOR_STRENGTH
        sporting_score = (round((tot_period_frac * raw_sport_avg + prior_w * SUBSEASON_PRIOR_MEAN) / (tot_period_frac + prior_w), 3)
                          if raw_sport_avg > 0.0 else 0.0)
        sporting_unadj = (round((tot_period_frac * raw_unadj_avg + prior_w * SUBSEASON_PRIOR_MEAN) / (tot_period_frac + prior_w), 3)
                          if raw_unadj_avg > 0.0 else 0.0)
    else:
        sporting_score = round(raw_sport_avg, 3)
        sporting_unadj = round(raw_unadj_avg, 3)

    signing.sporting_raw_unadjusted = round(max(0.0, min(10.0, sporting_unadj)), 3)
    signing.cumulative_impact = round(
        sum((e["season_sporting"] / 10.0) * e["date_fraction"] for e in evals), 2
    )
    signing.injury_games_missed = tot_inj_games
    signing.injury_days = tot_inj_days
    signing.used_allcomp = any_allcomp
    signing.spell_status = spell_status
    signing.loan_out_seasons = loan_out_seasons
    signing.is_mature = bool(signing.season <= last_season - MATURE_HORIZON_SEASONS)

    # ---- Axis 2: Pure Financial ROI (zero minutes, position/age/macro/Bosman-adjusted) ----
    mv_purchase = signing.mv_at_purchase
    mv_entry = signing.mv_at_entry or mv_purchase
    sale_fee = sale.get("fee_eur") if (sold and sale.get("fee_known") and sale.get("fee_eur") is not None) else None
    sale_mv = sale.get("mv") if sold else (dep.get("mv") if departed else None)
    mv_ends = [e["mv_end_of_season"] for e in evals if e.get("mv_end_of_season")]
    mv_last = mv_ends[-1] if mv_ends else None
    mv_exit = float(mv_last or sale_mv) if (mv_last or sale_mv) else None

    # Elapsed calendar years across the spell (fractional for winter moves; 0 for same-window flips)
    if is_same_window_flip and start_season == signing.season:
        elapsed_years = 0.0
    else:
        last_yr = max_season if (departed and max_season >= start_season) else max(seasons)
        if last_yr <= start_season:
            elapsed_years = max(0.25, float(evals[0]["date_fraction"]))
        else:
            first_f = float(evals[0]["date_fraction"]) if evals and evals[0]["season"] == start_season else 1.0
            last_f = (float(evals[-1]["date_fraction"])
                      if (departed and dep.get("window") == "winter" and evals and evals[-1]["season"] == last_yr)
                      else 1.0)
            elapsed_years = max(0.25, float(last_yr - start_season - 1) + first_f + last_f)

    exp_fac = bl.expected_mv_factor(age_entry, elapsed_years, start_season, group=signing.group)
    fee_floor = bl.fee_floor(signing.league)

    # Realized cash/MV end value (used for net_value_eur P&L accounting):
    # ANY release (Without Club / Retired) yields €0 realized value — paid OR free!
    if sale_fee is not None:
        realized_end_val: float | None = float(sale_fee)
    elif departed and not sold:
        realized_end_val = 0.0
    else:
        realized_end_val = float(mv_last) if mv_last is not None else None

    # Contract-amortised Bosman free exit handling (purely time-based -> ZERO minutes coupling!):
    # A player who finishes a 5-yr contract and leaves on a free shouldn't score 0.00 like a
    # 1-yr contract write-off, while still scoring below a cash resale (BOSMAN_MAX_CREDIT=0.80 < 1.0).
    is_free_exit = bool((sale_fee is not None and sale_fee == 0) or (departed and not sold))
    amort_frac = min(1.0, elapsed_years / BOSMAN_AMORT_YEARS) if BOSMAN_AMORT_YEARS > 0 else 0.0

    # 2a. Purchase efficiency (20%) — disclosed fees & confirmed frees only
    eff_u = _purchase_eff_unit(total_fee, signing.fee_known, signing.is_free, mv_purchase)

    # 2b. Position- & age-adjusted MV trajectory (30%)
    if is_free_exit and BOSMAN_MAX_CREDIT > 0 and mv_exit is not None and mv_exit > 0:
        # Residual MV discounted by forfeiture haircut (0.35 + 0.45 * amort_frac -> 0.44..0.80)
        mv_end_for_traj: float | None = (0.35 + (BOSMAN_MAX_CREDIT - 0.35) * amort_frac) * mv_exit
    else:
        mv_end_for_traj = realized_end_val
    mv_traj_u = _log_ratio_unit(mv_end_for_traj, mv_entry * exp_fac) if (mv_entry and mv_entry > 0) else None

    # 2c. Age- & league-floor-adjusted Net Asset Return (50%) — KNOWN FEES ONLY
    # (No longer fabricates cost_basis from mv_purchase when fee_known=False, preventing
    #  double-counting of mv_trajectory on the ~10% unknown-fee signings!)
    asset_ret_u: float | None = None
    if total_fee is not None:
        if (signing.is_free or total_fee == 0) and mv_purchase and mv_purchase > 0:
            # Free transfers carry implicit sign-on/wage opportunity cost scaling with MV
            # (prevents €0 frees in low-fee leagues or Mbappé-scale frees from auto-maxing 10/10).
            cost_basis = max(fee_floor, FREE_MV_COST_SHARE * float(mv_purchase))
        else:
            cost_basis = max(float(total_fee), fee_floor)
        expected_book = cost_basis * exp_fac
        if is_free_exit and BOSMAN_MAX_CREDIT > 0 and mv_exit is not None and mv_exit > 0:
            # Amortised service credit capped strictly below break-even (never profits on a free exit)
            end_for_asset: float | None = min(expected_book, BOSMAN_MAX_CREDIT * amort_frac * mv_exit)
        else:
            end_for_asset = realized_end_val
        asset_ret_u = _log_ratio_unit(end_for_asset, expected_book)

    fee_is_known = total_fee is not None
    signing.financial_confidence = "high" if fee_is_known else "low"

    if fee_is_known:
        fin_parts = [
            ("asset_return", asset_ret_u, 0.50),
            ("mv_trajectory", mv_traj_u, 0.30),
            ("purchase_eff", eff_u, 0.20),
        ]
        present_w = sum(w for _, u, w in fin_parts if u is not None)
        if present_w > 0:
            financial_score: float | None = round(
                10.0 * sum(u * w for _, u, w in fin_parts if u is not None) / present_w, 3
            )
        else:
            financial_score = None
    else:
        # Unknown fee: rely solely on MV trajectory mildly shrunk toward neutral 5.0
        if mv_traj_u is not None:
            shrunk_u = 0.75 * mv_traj_u + 0.25 * 0.50
            financial_score = round(10.0 * shrunk_u, 3)
        else:
            financial_score = None

    # Net value created (€): realized cash profit or residual MV minus total fee (strict cash/MV)
    net_val: int | None = None
    if total_fee is not None and realized_end_val is not None:
        net_val = int(round(realized_end_val - total_fee))

    # ---- Composite & Ex-Ante Weight ----
    w_f = (1.0 - COMPOSITE_SPORTING_WEIGHT) if fee_is_known else min(UNKNOWN_FEE_FIN_WEIGHT, 1.0 - COMPOSITE_SPORTING_WEIGHT)
    w_s = 1.0 - w_f
    if financial_score is not None:
        composite = round(max(0.0, min(10.0, w_s * sporting_score + w_f * financial_score)), 3)
    else:
        composite = round(max(0.0, min(10.0, sporting_score)), 3)

    signing.sporting_rating = round(max(0.0, min(10.0, sporting_score)), 3)
    signing.financial_rating = (round(max(0.0, min(10.0, financial_score)), 3)
                                if financial_score is not None else None)
    signing.overall_rating = composite
    signing.net_value_eur = net_val
    signing.sale_fee_eur = sale.get("fee_eur") if sold else None
    signing.sale_fee_known = sale.get("fee_known", False) if sold else False
    signing.sale_to_club_id = sale.get("to_club_id") if sold else None
    signing.sale_date_iso = sale.get("season") if sold else None

    signing._breakdown = {                  # type: ignore[attr-defined]
        "availability": round(10.0 * (sum(avail_list) / len(avail_list)), 2) if avail_list else 0.0,
        "quality_z": round(sum(z_list) / len(z_list), 2) if z_list else None,
        "sporting": signing.sporting_rating,
        "asset_return": round(10.0 * asset_ret_u, 2) if asset_ret_u is not None else None,
        "mv_trajectory": round(10.0 * mv_traj_u, 2) if mv_traj_u is not None else None,
        "purchase_eff": round(10.0 * eff_u, 2) if eff_u is not None else None,
        "financial": signing.financial_rating,
        "composite": signing.overall_rating,
    }
    signing._sold = sold                    # type: ignore[attr-defined]

    # Descriptive regular-season count (NOT used to inflate aggregation weight!)
    signing.successful_seasons = sum(
        1 for e in evals if (e.get("minutes_share") or 0) >= SUCCESS_MINUTES_SHARE
    )
    # Purely ex-ante investment weight
    signing.weight = bl.ex_ante_weight(
        signing.fee_eur, signing.fee_known, signing.mv_at_purchase, signing.league
    )


def score_loan(ds: Dataset, signing: Signing, last_season: int,
               baselines: Baselines | None = None) -> None:
    """Score a standalone (non-converting) incoming loan on a dedicated Loan Impact track.

    Evaluates Sporting Impact across the loan season (identical fee-blind engine) plus
    Loan-Fee Efficiency (rental fee vs 15% of MV), blended 80% Sporting / 20% Loan Eff."""
    bl = baselines or Baselines()
    s = signing.season
    seasons = [s]
    (evals, sport_seasons, sport_unadj_seasons, season_weights,
     avail_list, z_list, tot_inj_games, tot_inj_days, any_allcomp) = _evaluate_sporting_seasons(
        ds, signing, bl, seasons, s, signing.window, departed=False, dep=None
    )
    signing.season_evals = evals
    raw_sport = sport_seasons[0] if sport_seasons else 0.0
    tot_pf = sum(e["date_fraction"] for e in evals)
    if 0.0 < tot_pf < 1.0 and raw_sport > 0.0 and SUBSEASON_PRIOR_STRENGTH > 0:
        pw = (1.0 - tot_pf) * SUBSEASON_PRIOR_STRENGTH
        sporting_score = round((tot_pf * raw_sport + pw * SUBSEASON_PRIOR_MEAN) / (tot_pf + pw), 3)
    else:
        sporting_score = round(raw_sport, 3)

    signing.sporting_rating = round(max(0.0, min(10.0, sporting_score)), 3)
    signing.sporting_raw_unadjusted = round(max(0.0, min(10.0, sport_unadj_seasons[0] if sport_unadj_seasons else 0.0)), 3)
    signing.cumulative_impact = round(
        sum((e["season_sporting"] / 10.0) * e["date_fraction"] for e in evals), 2
    )
    signing.injury_games_missed = tot_inj_games
    signing.injury_days = tot_inj_days
    signing.used_allcomp = any_allcomp
    signing.spell_status = "loan"
    signing.is_mature = bool(s <= last_season - MATURE_HORIZON_SEASONS)

    # Loan-fee efficiency (0..10): free loan = 9.0; fee == 15% of MV = 5.0; >=30% = 0.0 (paid capped <=8.5)
    loan_eff: float | None = None
    mv = signing.mv_at_purchase
    fee = signing.fee_eur if signing.fee_known else None
    if fee is not None and mv and mv > 0:
        if fee == 0:
            loan_eff = 9.0
        else:
            # Annualised rental share of MV (pro-rated if winter loan)
            rental_bar = 0.15 * float(mv) * max(0.35, tot_pf)
            ratio = fee / max(rental_bar, 100_000.0)
            loan_eff = round(min(8.5, 10.0 * _clip01(1.0 - 0.5 * ratio)), 3)

    signing.financial_rating = loan_eff
    if loan_eff is not None:
        signing.overall_rating = round(max(0.0, min(10.0, 0.80 * signing.sporting_rating + 0.20 * loan_eff)), 3)
    else:
        signing.overall_rating = signing.sporting_rating
    signing.successful_seasons = sum(
        1 for e in evals if (e.get("minutes_share") or 0) >= SUCCESS_MINUTES_SHARE
    )
    signing.weight = bl.ex_ante_weight(signing.fee_eur, signing.fee_known, mv, signing.league)
    signing._breakdown = {                  # type: ignore[attr-defined]
        "availability": round(10.0 * (sum(avail_list) / len(avail_list)), 2) if avail_list else 0.0,
        "quality_z": round(sum(z_list) / len(z_list), 2) if z_list else None,
        "sporting": signing.sporting_rating,
        "loan_eff": loan_eff,
        "composite": signing.overall_rating,
    }
    signing._sold = False                   # type: ignore[attr-defined]
