"""Analysis orchestration: turn a Dataset into Dual-Axis scored signings and window grades.

Flow per (club, season, window):
  compute empirical baselines & loan-stitching index ->
  infer formation & detect squad problems -> build & stitch signings ->
  ex-ante classify -> Dual-Axis score (Sporting Impact + Pure Financial ROI + Composite) ->
  aggregate with purely ex-ante investment weights and within-league EB shrinkage.
"""
from __future__ import annotations

import collections

import numpy as np

import config
from . import baselines, classify, outbound, problems, scoring, stats, util
from .dataset import Dataset
from .models import Signing

HIT_THRESHOLD = 5.0   # a signing "hits" (contributes meaningfully) at composite >= 5
TOTAL_WINDOW_BUY_WEIGHT = 0.75       # Total Club Window Score: 75% Buying + 25% Selling
TOTAL_WINDOW_SELL_WEIGHT = 0.25

is_internal_promotion = util.is_internal_promotion


def _build_loan_index(ds: Dataset) -> dict[tuple[str, str], list[tuple[int, str, dict]]]:
    """Index incoming loan arrivals by (club_id, pid) for loan-to-permanent stitching."""
    idx: dict[tuple[str, str], list[tuple[int, str, dict]]] = collections.defaultdict(list)
    for (cid, s, w), tr in ds.transfers.items():
        for a in tr.get("arrivals", []):
            if a.get("fee", {}).get("loan"):
                idx[(cid, a["pid"])].append((s, w, a))
    for k in idx:
        idx[k].sort(key=lambda x: (x[0], 1 if x[1] == "winter" else 0))
    return idx


def _build_loan_out_index(ds: Dataset) -> set[tuple[str, str, int]]:
    """(club_id, pid, season) for players loaned OUT by club_id, used to distinguish
    returning loanees ('End of loan') from genuine standalone incoming loans."""
    out: set[tuple[str, str, int]] = set()
    for (cid, s, _w), tr in ds.transfers.items():
        for d in tr.get("departures", []):
            if d.get("fee", {}).get("loan"):
                out.add((cid, d["pid"], s))
    return out


def _find_stitched_loan(ds: Dataset, loan_idx: dict, club_id: str, pid: str,
                        season: int, window: str) -> tuple[int, str, dict] | None:
    """Find an immediately preceding incoming loan at `club_id` (s-1 or same-season
    summer) that converted into this permanent move. Excludes returning club-owned
    loanees by checking the player wasn't already on the club's roster before the loan."""
    cur_key = (season, 1 if window == "winter" else 0)
    cands = [
        (ls, lw, la) for (ls, lw, la) in loan_idx.get((club_id, pid), [])
        if ls >= season - 1
        and (ls, 1 if lw == "winter" else 0) < cur_key
        and ds.player_in_roster(pid, club_id, ls) is not None
        and ds.player_in_roster(pid, club_id, ls - 1) is None
    ]
    return cands[0] if cands else None


def _make_loan_signing(ds: Dataset, club_id: str, season: int, window: str,
                       arrival: dict, loan_out_idx: set[tuple[str, str, int]],
                       stitched_keys: set[tuple[str, str, int, str]]) -> Signing | None:
    """Build a Signing for a genuine standalone incoming loan (excluding End-of-loan
    returns and loans already stitched into a permanent signing)."""
    fee = arrival.get("fee", {})
    if not fee.get("loan"):
        return None
    pid = arrival["pid"]
    if (club_id, pid, season, window) in stitched_keys:
        return None
    age = arrival.get("age")
    if age is not None and age < 18:
        return None
    if is_internal_promotion(arrival.get("counterpart_club_name"), ds.club_name.get(club_id)):
        return None
    # Filter out "End of loan" returns (player belonged to this club & was loaned out prior)
    if any((club_id, pid, yr) in loan_out_idx for yr in (season - 2, season - 1, season)):
        return None
    if any(ds.player_in_roster(pid, club_id, yr) for yr in (season - 3, season - 2)):
        return None
    # Require the loanee actually appeared in the club's roster for this season (or had a paid loan fee)
    role = ds.player_in_roster(pid, club_id, season)
    has_fee = bool(fee.get("known") and (fee.get("eur") or 0) > 0)
    if role is None and not has_fee:
        return None
    if role is not None and role.minutes <= 0 and not has_fee:
        ac = (getattr(ds, "allcomp_minutes", None) or {}).get((club_id, season), {}).get(pid, 0)
        if ac <= 0:
            return None
    group = role.group if role else arrival.get("group", "MID")
    league = ds.club_league.get((club_id, season)) or arrival.get("league")
    return Signing(
        pid=pid, name=arrival.get("name", ""), position=arrival.get("position", ""),
        group=group, age_at_signing=age, club_id=club_id,
        league=league, season=season, window=window,
        fee_eur=fee.get("eur"), fee_known=bool(fee.get("known")),
        is_loan=True, is_free=bool(fee.get("known") and (fee.get("eur") or 0) == 0),
        mv_at_purchase=arrival.get("mv_at"), from_club_id=arrival.get("counterpart_club_id"),
        date_iso=None, mv_at_entry=arrival.get("mv_at"),
    )


def _make_signing(ds: Dataset, club_id: str, season: int, window: str,
                  arrival: dict, loan_idx: dict | None = None) -> Signing | None:
    fee = arrival.get("fee", {})
    # ignore standalone loan deals (loans that convert permanently are stitched below)
    if fee.get("loan"):
        return None
    age = arrival.get("age")
    if age is not None and age < 18:
        return None
    # ignore promotions from the club's own reserve/academy team (never flag disclosed paid fees)
    if not (fee.get("known") and (fee.get("eur") or 0) > 0) and is_internal_promotion(
        arrival.get("counterpart_club_name"), ds.club_name.get(club_id)
    ):
        return None
    # skip undocumented returns (no fee, no value or selling club)
    if not fee.get("known") and not (arrival.get("mv_at") and arrival.get("counterpart_club_id")):
        return None
    pid = arrival["pid"]
    # unknown-fee arrival of a player already on this club's prior senior roster is
    # an internal promotion / re-registration, not a new market transfer
    if not fee.get("known") and any(
        ds.player_in_roster(pid, club_id, yr) for yr in range(season - 5, season)
    ):
        return None

    # Loan-to-permanent stitching (e.g. Raya, Ødegaard, Barella, Romero, Porro)
    stitched = _find_stitched_loan(ds, loan_idx or {}, club_id, pid, season, window)
    loan_fee = 0
    stitched_loan = False
    spell_start_s = season
    spell_start_w = window
    mv_entry = arrival.get("mv_at")
    fee_eur = fee.get("eur")
    fee_known = bool(fee.get("known"))
    if stitched is not None:
        ls, lw, la = stitched
        stitched_loan = True
        spell_start_s = ls
        spell_start_w = lw
        lf = la.get("fee", {})
        if lf.get("known") and (lf.get("eur") or 0) > 0:
            loan_fee = int(lf["eur"])
            if fee_known and fee_eur is not None:
                fee_eur = int(fee_eur) + loan_fee
        if la.get("mv_at"):
            mv_entry = la["mv_at"]

    role = ds.player_in_roster(pid, club_id, season) or ds.player_in_roster(pid, club_id, spell_start_s)
    group = role.group if role else arrival.get("group", "MID")
    league = ds.club_league.get((club_id, season)) or arrival.get("league")
    return Signing(
        pid=pid, name=arrival.get("name", ""), position=arrival.get("position", ""),
        group=group, age_at_signing=arrival.get("age"), club_id=club_id,
        league=league, season=season, window=window,
        fee_eur=fee_eur, fee_known=fee_known,
        is_loan=False, is_free=bool(fee.get("free")) and loan_fee == 0,
        mv_at_purchase=arrival.get("mv_at"), from_club_id=arrival.get("counterpart_club_id"),
        date_iso=None,
        stitched_loan=stitched_loan, loan_fee_eur=loan_fee,
        spell_start_season=spell_start_s, spell_start_window=spell_start_w,
        mv_at_entry=mv_entry,
    )


def compute_starter_baselines(ds: Dataset, starter_share: float | None = None) -> dict:
    """Per (league, season, slot) average rating over STARTERS only (used for problem detection)."""
    thr = config.STARTER_MINUTES_SHARE if starter_share is None else starter_share
    starter: dict = {}
    allp: dict = {}
    for (cid, s), roster in ds.rosters.items():
        lg = ds.club_league.get((cid, s))
        if not lg or (lg, s) not in ds.ratings_index:
            continue
        avail = ds.available_minutes(cid, s, lg)
        cname = ds.club_name.get(cid, "")
        for p in roster:
            if p.minutes <= 0 or not avail:
                continue
            r = ds.rating(lg, s, p.name, cname, minutes=p.minutes)
            if r is None:
                continue
            key = (lg, s, p.group)
            a = allp.setdefault(key, [0.0, 0.0])
            a[0] += r * p.minutes
            a[1] += p.minutes
            if p.minutes / avail >= thr:
                b = starter.setdefault(key, [0.0, 0.0])
                b[0] += r * p.minutes
                b[1] += p.minutes
    out = {}
    for key, (num, den) in allp.items():
        sn, sd = starter.get(key, [0.0, 0.0])
        out[key] = round((sn / sd) if sd > 0 else (num / den), 3)
    return out


def analyze(ds: Dataset, log=print, bootstrap: bool = True) -> dict:
    last_season = max(ds.seasons)
    ds.pos_rating_avg = compute_starter_baselines(ds)
    bl = baselines.compute(ds)
    avg_spend = classify.compute_avg_spend(ds)
    loan_idx = _build_loan_index(ds)
    loan_out_idx = _build_loan_out_index(ds)

    blocks: list[tuple] = []          # (club_id, season, window, flags, sigs, prior_addr)
    all_signings: list[Signing] = []
    stitched_loan_keys: set[tuple[str, str, int, str]] = set()

    club_seasons = sorted({(cid, s) for (cid, s, w) in ds.transfers
                           if s in ds.seasons})
    for club_id, season in club_seasons:
        flags = problems.detect(ds, club_id, season)
        sold = classify.departed_groups(ds, club_id, season)
        season_addressed: set[str] = set()
        for window in config.WINDOWS:
            tr = ds.transfers.get((club_id, season, window))
            if not tr:
                continue
            sigs: list[Signing] = []
            for arrival in tr.get("arrivals", []):
                sg = _make_signing(ds, club_id, season, window, arrival, loan_idx=loan_idx)
                if sg is None:
                    continue
                if sg.stitched_loan and sg.spell_start_season is not None and sg.spell_start_window:
                    stitched_loan_keys.add((club_id, sg.pid, sg.spell_start_season, sg.spell_start_window))
                classify.classify(sg, flags, avg_spend.get(club_id), sold)
                if sg.stitched_loan:
                    sg.classification.append("loan_to_permanent")
                scoring.score_signing(ds, sg, last_season, baselines=bl)
                # No outcome-conditioned dropping: cheap flops stay in at their low
                # ex-ante weight (0.5) so cheap hits and cheap misses are symmetric.
                sigs.append(sg)
                all_signings.append(sg)
            season_addressed |= {s.group for s in sigs if s.addressed_problem}
            blocks.append((club_id, season, window, flags, sigs, set(season_addressed)))

    # Dedicated standalone incoming-loan track (excludes stitched loans & End-of-loan returns)
    all_loans: list[Signing] = []
    for club_id, season in club_seasons:
        for window in config.WINDOWS:
            tr = ds.transfers.get((club_id, season, window))
            if not tr:
                continue
            for arrival in tr.get("arrivals", []):
                ln = _make_loan_signing(ds, club_id, season, window, arrival,
                                        loan_out_idx=loan_out_idx,
                                        stitched_keys=stitched_loan_keys)
                if ln is None:
                    continue
                scoring.score_loan(ds, ln, last_season, baselines=bl)
                all_loans.append(ln)

    # Outbound sales & Bosman asset leakage (the selling half of windows)
    outb = outbound.analyze_outbound(ds, bl)
    outb_win_map = outb["by_window_map"]

    windows = [_window_record(ds, cid, s, w, sigs, flags, prior_addressed=prior_addr,
                              outb_win=outb_win_map.get((cid, s, w)))
               for (cid, s, w, flags, sigs, prior_addr) in blocks]

    _apply_chronic(ds, windows)
    priors = _league_priors(all_signings, "overall_rating")
    priors_sport = _league_priors(all_signings, "sporting_rating")
    priors_fin = _league_priors(all_signings, "financial_rating")

    k = _data_driven_k(all_signings, "overall_rating")
    k_sport = _data_driven_k(all_signings, "sporting_rating")
    k_fin = _data_driven_k(all_signings, "financial_rating")

    rollups = _rollups(
        ds, windows, all_signings,
        priors, priors_sport, priors_fin,
        k, k_sport, k_fin,
        outb=outb, loans=all_loans, bootstrap=bootstrap,
    )
    club_shrunk = {r["club_id"]: r["rating_shrunk"] for r in rollups["by_club"]}
    club_sport_shrunk = {r["club_id"]: r["sporting_shrunk"] for r in rollups["by_club"]}
    club_fin_shrunk = {r["club_id"]: r["financial_shrunk"] for r in rollups["by_club"]}
    _apply_shrinkage(
        windows, priors, priors_sport, priors_fin,
        club_shrunk, club_sport_shrunk, club_fin_shrunk,
        k, k_sport, k_fin,
    )
    n_stitched = sum(1 for s in all_signings if s.stitched_loan)
    log(f"Analyzed {len(all_signings)} permanent signings ({n_stitched} stitched), "
        f"{len(all_loans)} standalone loans, and {len(outb['sales'])} outbound sales "
        f"across {len(windows)} windows (k={k} / sport={k_sport} / fin={k_fin}).")
    return {
        "windows": windows, "signings": all_signings, "loans": all_loans,
        "outbound": outb, "rollups": rollups,
        "league_priors": priors, "league_priors_sporting": priors_sport,
        "league_priors_financial": priors_fin,
        "shrinkage_k": k, "shrinkage_k_sporting": k_sport, "shrinkage_k_financial": k_fin,
    }


def _data_driven_k(signings: list[Signing], attr: str = "overall_rating",
                   min_n: int = 5) -> float:
    """Empirical-Bayes shrinkage strength from within-league variance components."""
    lg_vals: dict[str, list[float]] = {}
    for s in signings:
        v = getattr(s, attr, None)
        if v is not None:
            lg_vals.setdefault(s.league, []).append(float(v))
    lg_mean = {lg: (sum(v) / len(v)) for lg, v in lg_vals.items() if v}
    byc: dict = {}
    for s in signings:
        v = getattr(s, attr, None)
        if v is not None:
            byc.setdefault(s.club_id, []).append(float(v) - lg_mean.get(s.league, 0.0))
    groups = [v for v in byc.values() if len(v) >= min_n]
    return round(stats.estimate_shrinkage_k(groups), 1)


def _league_priors(signings: list[Signing], attr: str = "overall_rating") -> dict:
    """Ex-ante weighted mean per league for `attr`."""
    acc: dict = {}
    for s in signings:
        v = getattr(s, attr, None)
        if v is None:
            continue
        a = acc.setdefault(s.league, [0.0, 0.0])
        a[0] += float(v) * s.weight
        a[1] += s.weight
    return {lg: round(num / den, 3) for lg, (num, den) in acc.items() if den}


def _apply_shrinkage(windows: list[dict], priors: dict, priors_sport: dict, priors_fin: dict,
                     club_shrunk: dict, club_sport: dict, club_fin: dict,
                     k: float, k_sport: float, k_fin: float) -> None:
    """Hierarchical partial pooling: shrink each window toward its club's shrunk level."""
    for w in windows:
        cid, lg = w["club_id"], w["league"]
        neff = w.get("n_eff") if w.get("n_eff") is not None else float(w["n_signings"])
        prior = club_shrunk.get(cid) or priors.get(lg)
        w["window_rating_shrunk"] = stats.shrink(w["window_rating"], neff, prior, k)
        w["sporting_shrunk"] = stats.shrink(
            w.get("sporting_rating"), neff, club_sport.get(cid) or priors_sport.get(lg), k_sport)
        neff_fin = w.get("n_eff_fin") if w.get("n_eff_fin") is not None else neff
        w["financial_shrunk"] = stats.shrink(
            w.get("financial_rating"), neff_fin, club_fin.get(cid) or priors_fin.get(lg), k_fin)
        w["shrink_target"] = prior
        w["league_prior"] = priors.get(lg)


def _weighted(sigs: list[Signing], attr: str = "overall_rating") -> float | None:
    num = den = 0.0
    for s in sigs:
        v = getattr(s, attr, None)
        if v is None:
            continue
        num += float(v) * s.weight
        den += s.weight
    return round(num / den, 3) if den else None


def _eff_n(sigs: list[Signing], attr: str = "overall_rating") -> float:
    return stats.effective_n([s.weight for s in sigs if getattr(s, attr, None) is not None])


def _organically_resolved(ds: Dataset, club_id: str, season: int,
                          flags: dict) -> set:
    """Problem slots filled by incumbents or internally-promoted players
    (no market transfer required). Uses Phase B all-comp minutes when present."""
    league = ds.club_league.get((club_id, season))
    club_name = ds.club_name.get(club_id, "")
    resolved: set = set()
    for g, flag in flags.items():
        if not flag.is_problem:
            continue
        league_r = ds.pos_avg_rating(league, season, g) if league else None
        qualifying = 0
        for p in ds.roster(club_id, season):
            if p.group != g:
                continue
            mins, avail, used_ac = ds.effective_minutes_and_avail(p.pid, club_id, season, league)
            thr = (config.STARTER_MINUTES_SHARE * (0.75 / 0.85)) if used_ac else config.STARTER_MINUTES_SHARE
            if not avail or mins / avail < thr:
                continue
            if league_r is None:
                qualifying += 1
            else:
                r = ds.rating(league, season, p.name, club_name, minutes=p.minutes) if league else None
                if r is not None and r >= league_r:
                    qualifying += 1
            if qualifying >= flag.required:
                resolved.add(g)
                break
    return resolved


def _window_record(ds: Dataset, club_id: str, season: int, window: str,
                   sigs: list[Signing], flags,
                   prior_addressed: set[str] | None = None,
                   outb_win: dict | None = None) -> dict:
    validated = {g: f for g, f in flags.items() if f.validated}
    problem_groups = {g for g, f in flags.items() if f.is_problem}
    market_addressed = {s.group for s in sigs if s.addressed_problem} | (prior_addressed or set())
    organic = _organically_resolved(ds, club_id, season, flags)
    addressed = market_addressed | organic
    formation = next((f.formation for f in flags.values()), None)
    net_vals = [s.net_value_eur for s in sigs if s.net_value_eur is not None]
    last_s = max(ds.seasons) if ds.seasons else season
    ow = outb_win or {}
    return {
        "club_id": club_id, "club": ds.club_name.get(club_id, club_id),
        "league": ds.club_league.get((club_id, season)),
        "season": season, "season_label": util.season_label(season),
        "window": window,
        "is_mature": bool(season <= last_s - scoring.MATURE_HORIZON_SEASONS),
        "formation": formation,
        "n_signings": len(sigs),
        "n_starter": sum(1 for s in sigs if s.is_starter_signing),
        "n_rotation": sum(1 for s in sigs if not s.is_starter_signing),
        "weight_sum": round(sum(s.weight for s in sigs), 2),
        "n_eff": round(_eff_n(sigs, "overall_rating"), 2),
        "n_eff_fin": round(_eff_n(sigs, "financial_rating"), 2),
        "window_rating": _weighted(sigs, "overall_rating"),
        "sporting_rating": _weighted(sigs, "sporting_rating"),
        "financial_rating": _weighted(sigs, "financial_rating"),
        "net_value_m": round(sum(net_vals) / 1e6, 2) if net_vals else None,
        "n_sales": ow.get("n_sales", 0),
        "sales_revenue_m": ow.get("sales_revenue_m", 0.0),
        "bosman_leakage_m": ow.get("bosman_leakage_m", 0.0),
        "selling_score": ow.get("selling_score"),
        "problems": sorted(problem_groups),
        "validated_problems": sorted(validated),
        "problems_addressed": sorted(addressed & problem_groups),
        "problems_unaddressed": sorted(problem_groups - addressed),
        "signings": [_signing_summary(ds, s) for s in sigs],
        "chronic_unaddressed": [],
        "problem_resolution": None,
        "window_grade": None,
    }


def _signing_summary(ds: Dataset, s: Signing) -> dict:
    return {
        "pid": s.pid, "name": s.name, "group": s.group,
        "age": s.age_at_signing,
        "type": "starter" if s.is_starter_signing else "rotation",
        "weight": s.weight, "successful_seasons": s.successful_seasons,
        "cumulative_impact": s.cumulative_impact,
        "stitched_loan": s.stitched_loan, "loan_fee_eur": s.loan_fee_eur,
        "labels": s.classification,
        "fee_eur": s.fee_eur, "fee_known": s.fee_known, "is_free": s.is_free,
        "mv_at_purchase": s.mv_at_purchase, "mv_at_entry": s.mv_at_entry,
        "from_club": ds.club_name.get(s.from_club_id or "", s.from_club_id),
        "sold": getattr(s, "_sold", False),
        "sale_fee_eur": s.sale_fee_eur,
        "net_value_eur": s.net_value_eur,
        "sporting_rating": s.sporting_rating,
        "sporting_unadjusted": s.sporting_raw_unadjusted,
        "financial_rating": s.financial_rating,
        "rating": s.overall_rating,
        "injury_games_missed": s.injury_games_missed,
        "injury_days": s.injury_days,
        "used_allcomp": s.used_allcomp,
        "spell_status": s.spell_status,
        "loan_out_seasons": s.loan_out_seasons,
        "is_mature": s.is_mature,
        "financial_confidence": s.financial_confidence,
        "fee_confidence": "known" if s.fee_known else "estimated",
        "breakdown": getattr(s, "_breakdown", {}),
        "seasons_evaluated": len(s.season_evals),
        "season_evals": s.season_evals,
    }


def _apply_chronic(ds: Dataset, windows: list[dict]) -> None:
    """Track formation-aware chronic problems and compute window strategy grade.

    Recruitment `window_rating` stays pure (unpenalised); chronic penalties
    apply strictly to `problem_resolution` and the blended `window_grade` so
    squad strategy is evaluated cleanly alongside recruitment quality."""
    by_club: dict[str, list[dict]] = {}
    for w in windows:
        by_club.setdefault(w["club_id"], []).append(w)
    for club_id, ws in by_club.items():
        ws.sort(key=lambda w: (w["season"], 0 if w["window"] == "summer" else 1))
        streak: dict[str, int] = {}
        for w in ws:
            unresolved = set(w["validated_problems"]) - set(w["problems_addressed"])
            chronic = []
            for g in w["validated_problems"]:
                if g in unresolved:
                    streak[g] = streak.get(g, 0) + 1
                    if streak[g] >= config.CHRONIC_WINDOW_THRESHOLD:
                        chronic.append(g)
                else:
                    streak[g] = 0
            for g in list(streak):
                if g not in w["validated_problems"]:
                    streak[g] = 0
            w["chronic_unaddressed"] = sorted(chronic)
            raw = w["window_rating"]
            w["window_rating_raw"] = raw
            vp = w["validated_problems"]
            vp_addressed = len(set(w["problems_addressed"]) & set(vp))
            res = (vp_addressed / len(vp)) if vp else 1.0
            pr = res * 10.0 - config.PENALTY_PER_CHRONIC_POSITION / 10.0 * len(chronic)
            w["problem_resolution"] = round(max(0.0, min(10.0, pr)), 2)
            if raw is not None:
                w["window_grade"] = round(
                    config.META_RECRUITMENT_WEIGHT * raw
                    + config.META_PROBLEM_WEIGHT * w["problem_resolution"], 3)


def _hit_stats(sigs: list[Signing]) -> dict:
    """Two-part view: hit rate (composite >= 5/10), quality given hit, median."""
    rs = [s.overall_rating for s in sigs if s.overall_rating is not None]
    if not rs:
        return {"hit_rate": None, "quality_given_hit": None, "median": None}
    hits = [r for r in rs if r >= HIT_THRESHOLD]
    return {
        "hit_rate": round(len(hits) / len(rs), 3),
        "quality_given_hit": round(float(np.mean(hits)), 2) if hits else None,
        "median": round(float(np.median(rs)), 2),
    }


def _net_val_m(sigs: list[Signing]) -> float | None:
    vals = [s.net_value_eur for s in sigs if s.net_value_eur is not None]
    return round(sum(vals) / 1e6, 1) if vals else None


def _rollups(ds: Dataset, windows: list[dict], signings: list[Signing],
             priors: dict, priors_sport: dict, priors_fin: dict,
             k: float, k_sport: float, k_fin: float,
             outb: dict | None = None, loans: list[Signing] | None = None,
             bootstrap: bool = True) -> dict:
    by_club_season: dict = {}
    by_club: dict = {}
    by_league: dict = {}
    by_slot: dict = {}
    for s in signings:
        by_club_season.setdefault((s.club_id, s.season), []).append(s)
        by_club.setdefault(s.club_id, []).append(s)
        by_league.setdefault(s.league, []).append(s)
        by_slot.setdefault(s.group, []).append(s)

    loans = loans or []
    loans_by_club: dict[str, list[Signing]] = collections.defaultdict(list)
    for ln in loans:
        loans_by_club[ln.club_id].append(ln)

    outb_club_map = (outb or {}).get("by_club_map", {})

    # Mature-cohort priors (2019..last_season-2) for clean right-censoring-free comparisons
    mature_sigs = [s for s in signings if s.is_mature]
    m_priors = _league_priors(mature_sigs, "overall_rating")
    m_priors_sport = _league_priors(mature_sigs, "sporting_rating")
    m_priors_fin = _league_priors(mature_sigs, "financial_rating")

    def club_league(sigs):
        return max(set(x.league for x in sigs), key=[x.league for x in sigs].count)

    club_season_rows = []
    for (cid, season), sigs in by_club_season.items():
        lg = ds.club_league.get((cid, season))
        comp = _weighted(sigs, "overall_rating")
        sp = _weighted(sigs, "sporting_rating")
        fn = _weighted(sigs, "financial_rating")
        club_season_rows.append({
            "club": ds.club_name.get(cid, cid), "club_id": cid, "season": season,
            "season_label": util.season_label(season), "league": lg,
            "is_mature": bool(sigs[0].is_mature) if sigs else True,
            "n_signings": len(sigs),
            "rating": comp,
            "rating_shrunk": stats.shrink(comp, _eff_n(sigs, "overall_rating"), priors.get(lg), k),
            "sporting": sp,
            "sporting_shrunk": stats.shrink(sp, _eff_n(sigs, "sporting_rating"), priors_sport.get(lg), k_sport),
            "financial": fn,
            "financial_shrunk": stats.shrink(fn, _eff_n(sigs, "financial_rating"), priors_fin.get(lg), k_fin),
            "net_value_m": _net_val_m(sigs),
            **_hit_stats(sigs),
        })
    club_season_rows.sort(key=lambda r: -(r["rating_shrunk"] or 0))

    club_rows = []
    for cid, sigs in by_club.items():
        lg = club_league(sigs)
        comp = _weighted(sigs, "overall_rating")
        sp = _weighted(sigs, "sporting_rating")
        fn = _weighted(sigs, "financial_rating")
        r_shr = stats.shrink(comp, _eff_n(sigs, "overall_rating"), priors.get(lg), k)
        sp_shr = stats.shrink(sp, _eff_n(sigs, "sporting_rating"), priors_sport.get(lg), k_sport)
        fn_shr = stats.shrink(fn, _eff_n(sigs, "financial_rating"), priors_fin.get(lg), k_fin)

        # Within-league excess skill (eliminates league-prior distortion in global rankings!)
        r_exc = round(r_shr - priors[lg], 3) if (r_shr is not None and lg in priors) else None
        sp_exc = round(sp_shr - priors_sport[lg], 3) if (sp_shr is not None and lg in priors_sport) else None
        fn_exc = round(fn_shr - priors_fin[lg], 3) if (fn_shr is not None and lg in priors_fin) else None

        # Mature-only rollups (seasons <= last_season - 2)
        ms = [s for s in sigs if s.is_mature]
        m_comp = _weighted(ms, "overall_rating") if ms else None
        m_sp = _weighted(ms, "sporting_rating") if ms else None
        m_fn = _weighted(ms, "financial_rating") if ms else None
        m_shr = stats.shrink(m_comp, _eff_n(ms, "overall_rating"), m_priors.get(lg), k) if ms else None
        m_sp_shr = stats.shrink(m_sp, _eff_n(ms, "sporting_rating"), m_priors_sport.get(lg), k_sport) if ms else None
        m_fn_shr = stats.shrink(m_fn, _eff_n(ms, "financial_rating"), m_priors_fin.get(lg), k_fin) if ms else None
        m_exc = round(m_shr - m_priors[lg], 3) if (m_shr is not None and lg in m_priors) else None
        m_sp_exc = round(m_sp_shr - m_priors_sport[lg], 3) if (m_sp_shr is not None and lg in m_priors_sport) else None
        m_fn_exc = round(m_fn_shr - m_priors_fin[lg], 3) if (m_fn_shr is not None and lg in m_priors_fin) else None
        m_hs = _hit_stats(ms) if ms else {"hit_rate": None}

        # Outbound selling + standalone loan metrics
        ob = outb_club_map.get(cid, {})
        sell_shr = ob.get("selling_score_shrunk")
        tot_win = (
            round(TOTAL_WINDOW_BUY_WEIGHT * r_shr + TOTAL_WINDOW_SELL_WEIGHT * sell_shr, 3)
            if (r_shr is not None and sell_shr is not None and ob.get("n_sales", 0) >= 3)
            else r_shr
        )
        m_tot_win = (
            round(TOTAL_WINDOW_BUY_WEIGHT * m_shr + TOTAL_WINDOW_SELL_WEIGHT * sell_shr, 3)
            if (m_shr is not None and sell_shr is not None and ob.get("n_sales", 0) >= 3)
            else m_shr
        )
        c_loans = loans_by_club.get(cid, [])

        club_rows.append({
            "club": ds.club_name.get(cid, cid), "club_id": cid, "league": lg,
            "leagues": sorted({x.league for x in sigs if x.league}),
            "n_signings": len(sigs),
            "rating": comp,
            "rating_shrunk": r_shr,
            "rating_excess": r_exc,
            "sporting": sp,
            "sporting_shrunk": sp_shr,
            "sporting_excess": sp_exc,
            "financial": fn,
            "financial_shrunk": fn_shr,
            "financial_excess": fn_exc,
            "cumulative_impact": round(sum(s.cumulative_impact for s in sigs), 1),
            "net_value_m": _net_val_m(sigs),
            # Mature-cohort rollups
            "mature_n": len(ms),
            "mature_rating": m_comp,
            "mature_rating_shrunk": m_shr,
            "mature_sporting_shrunk": m_sp_shr,
            "mature_financial_shrunk": m_fn_shr,
            "mature_excess": m_exc,
            "mature_sporting_excess": m_sp_exc,
            "mature_financial_excess": m_fn_exc,
            "mature_net_value_m": _net_val_m(ms) if ms else None,
            "mature_hit_rate": m_hs.get("hit_rate"),
            "mature_total_window_score": m_tot_win,
            # Outbound selling & total window score
            "n_sales": ob.get("n_sales", 0),
            "sales_revenue_m": ob.get("sales_revenue_m", 0.0),
            "sale_premium_pct": ob.get("sale_premium_pct"),
            "academy_sales_m": ob.get("academy_sales_m", 0.0),
            "n_bosman_leaks": ob.get("n_bosman_leaks", 0),
            "bosman_leakage_m": ob.get("bosman_leakage_m", 0.0),
            "selling_score": ob.get("selling_score"),
            "selling_score_shrunk": sell_shr,
            "selling_excess": ob.get("selling_excess"),
            "total_window_score": tot_win,
            # Standalone incoming loans
            "n_loans": len(c_loans),
            "loan_rating": _weighted(c_loans, "overall_rating") if c_loans else None,
            "loan_sporting": _weighted(c_loans, "sporting_rating") if c_loans else None,
            **_hit_stats(sigs),
        })

    if bootstrap:
        arrays = {cid: np.array([s.overall_rating or 0 for s in sigs])
                  for cid, sigs in by_club.items()}
        weights = {cid: np.array([s.weight for s in sigs])
                   for cid, sigs in by_club.items()}
        seasons_map = {cid: np.array([s.season for s in sigs])
                       for cid, sigs in by_club.items()}
        club_lg_map = {cid: club_league(sigs) for cid, sigs in by_club.items()}
        club_prior = {cid: priors.get(club_lg_map[cid]) or 0 for cid in by_club}
        eligible = {cid for cid, sigs in by_club.items() if len(sigs) >= 10}
        ci = stats.bootstrap_club_intervals(
            arrays, weights, club_prior, k, eligible,
            club_league=club_lg_map, club_seasons=seasons_map,
        )
        for r in club_rows:
            r.update(ci.get(r["club_id"], {}))
    club_rows.sort(key=lambda r: -(r["rating_shrunk"] or 0))

    league_rows = sorted(
        [{
            "league": lg, "n_signings": len(sigs),
            "rating": _weighted(sigs, "overall_rating"),
            "sporting": _weighted(sigs, "sporting_rating"),
            "financial": _weighted(sigs, "financial_rating"),
        } for lg, sigs in by_league.items()],
        key=lambda r: -(r["rating"] or 0))

    # market efficiency by position
    pos_rows = []
    for slot, sigs in by_slot.items():
        fees = [s.fee_eur for s in sigs if s.fee_known and s.fee_eur]
        prem = [(s.mv_at_purchase - s.fee_eur) / s.mv_at_purchase
                for s in sigs if s.fee_known and s.fee_eur and s.mv_at_purchase]
        rats = [s.overall_rating for s in sigs if s.overall_rating is not None]
        avg_fee = (sum(fees) / len(fees)) if fees else 0
        pos_rows.append({
            "slot": slot, "position": config.SLOT_NAMES.get(slot, slot),
            "n_signings": len(sigs),
            "avg_fee_m": round(avg_fee / 1e6, 2),
            "avg_premium_pct": round(100 * sum(prem) / len(prem), 1) if prem else None,
            "avg_rating": round(sum(rats) / len(rats), 2) if rats else None,
            "avg_sporting": _weighted(sigs, "sporting_rating"),
            "avg_financial": _weighted(sigs, "financial_rating"),
            "rating_per_10m": round((sum(rats) / len(rats)) / (avg_fee / 1e7), 2)
            if rats and avg_fee >= 1e6 else None,
        })
    pos_rows.sort(key=lambda r: -(r["avg_premium_pct"] or -999))

    return {
        "overall_rating": _weighted(signings, "overall_rating"),
        "overall_sporting": _weighted(signings, "sporting_rating"),
        "overall_financial": _weighted(signings, "financial_rating"),
        "mature_overall_rating": _weighted(mature_sigs, "overall_rating") if mature_sigs else None,
        "mature_league_priors": m_priors,
        "mature_league_priors_sporting": m_priors_sport,
        "mature_league_priors_financial": m_priors_fin,
        "by_club_season": club_season_rows,
        "by_club": club_rows,
        "by_league": league_rows,
        "by_position": pos_rows,
        "league_priors": priors,
        "league_priors_sporting": priors_sport,
        "league_priors_financial": priors_fin,
        "shrinkage_k": k,
        "shrinkage_k_sporting": k_sport,
        "shrinkage_k_financial": k_fin,
        "outbound_summary": {
            "n_sales": len((outb or {}).get("sales", [])),
            "total_sales_bn": (outb or {}).get("total_sales_bn", 0.0),
            "n_bosman_leaks": len((outb or {}).get("bosman_leaks", [])),
            "total_bosman_leakage_bn": (outb or {}).get("total_bosman_leakage_bn", 0.0),
            "shrinkage_k": (outb or {}).get("shrinkage_k"),
            "league_priors": (outb or {}).get("league_priors", {}),
        },
        "loans_summary": {
            "n_loans": len(loans),
            "overall_loan_rating": _weighted(loans, "overall_rating") if loans else None,
            "overall_loan_sporting": _weighted(loans, "sporting_rating") if loans else None,
        },
    }
