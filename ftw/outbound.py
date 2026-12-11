"""Outbound Sales & Retention evaluation (the selling half of transfer windows).

Evaluates permanent departures already stored in Dataset.transfers (zero new scraping):
  1. Sale Execution (0..10):
       Realised sale fee vs Transfermarkt market value at departure using a
       symmetric log2 ratio (sold at MV -> 5.0, +40% -> 6.9, 2x -> 9.0, 0.5x -> 1.0),
       weighted ex-ante by sqrt(max(fee, MV) / league_median_fee).
  2. Prime-Age Bosman Asset Leakage:
       Tracks free departures / releases of valuable prime-age assets (age <= 29,
       MV >= €2m) — e.g. Mbappé, Trent, Donnarumma, Jonathan David — and enters
       major leaks (>= €5m) into the club's Selling Execution score so letting
       stars walk for free cannot be hidden behind high fees on other sales.
  3. Academy / Homegrown Monetization:
       Identifies pure-profit sales of players who never arrived via a paid
       permanent transfer to that club in the tracked dataset (or arrived via
       internal promotion / aged <= 18 for €0).
"""
from __future__ import annotations

import collections
import math

import config
from . import stats, util
from .baselines import Baselines
from .dataset import Dataset

SALE_LOG2_SPAN = 2.5          # +/-1.25 doublings (~2.38x / 0.42x MV) -> 10.0 / 0.0
BOSMAN_LEAK_MAX_AGE = 29      # prime-age cutoff (30+ free exits are normal contract wind-downs)
BOSMAN_LEAK_MIN_MV = 2_000_000
BOSMAN_SCORE_MIN_MV = 5_000_000  # prime leaks >= €5m also dock Selling Execution score
BOSMAN_LEAK_WEIGHT_SCALE = 0.50  # half-weight vs paid sales so 1 leak docks without erasing 20 sales


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _sale_exec_score(fee_eur: int, mv_at: int | None) -> float | None:
    if not mv_at or mv_at <= 0 or fee_eur <= 0:
        return None
    lr = math.log2(max(0.125, float(fee_eur) / float(mv_at)))
    return round(10.0 * _clip01(0.5 + lr / SALE_LOG2_SPAN), 3)


def _bosman_leak_score(mv_at: int) -> float:
    # €5m free loss -> 3.0/10; €10m -> 1.5/10; >=€20m -> 0.0/10
    ratio = max(1.0, float(mv_at) / float(BOSMAN_SCORE_MIN_MV))
    return round(10.0 * _clip01(0.30 - 0.15 * math.log2(ratio)), 3)


def _paid_arrival_pids(ds: Dataset) -> dict[str, set[str]]:
    """Map club_id -> set of pids that arrived via a paid permanent transfer."""
    paid: dict[str, set[str]] = collections.defaultdict(set)
    for (cid, _s, _w), tr in ds.transfers.items():
        for a in tr.get("arrivals", []):
            fee = a.get("fee", {})
            if not fee.get("loan") and fee.get("known") and (fee.get("eur") or 0) > 0:
                paid[cid].add(a["pid"])
    return paid


def _internal_promo_pids(ds: Dataset) -> dict[str, set[str]]:
    """Map club_id -> set of pids explicitly promoted from own reserve/academy."""
    promos: dict[str, set[str]] = collections.defaultdict(set)
    for (cid, _s, _w), tr in ds.transfers.items():
        cname = ds.club_name.get(cid)
        for a in tr.get("arrivals", []):
            if util.is_internal_promotion(a.get("counterpart_club_name"), cname):
                promos[cid].add(a["pid"])
    return promos


def analyze_outbound(ds: Dataset, bl: Baselines) -> dict:
    """Evaluate all permanent departures across 2019..last_season."""
    paid_in = _paid_arrival_pids(ds)
    promos = _internal_promo_pids(ds)

    sales: list[dict] = []
    leaks: list[dict] = []
    by_club_items: dict[str, list[dict]] = collections.defaultdict(list)
    by_club_leaks: dict[str, list[dict]] = collections.defaultdict(list)
    by_win_items: dict[tuple[str, int, str], list[dict]] = collections.defaultdict(list)
    by_win_leaks: dict[tuple[str, int, str], list[dict]] = collections.defaultdict(list)
    club_leagues: dict[str, list[str]] = collections.defaultdict(list)

    for (cid, season, window), tr in ds.transfers.items():
        if season not in ds.seasons:
            continue
        lg = ds.club_league.get((cid, season))
        cname = ds.club_name.get(cid, cid)
        for d in tr.get("departures", []):
            fee = d.get("fee", {})
            if fee.get("loan"):
                continue
            fee_known = bool(fee.get("known"))
            fee_eur = fee.get("eur")
            to_name = d.get("counterpart_club_name")
            # Never treat a disclosed paid market sale (> €0) as an internal reserve transfer
            if not (fee_known and (fee_eur or 0) > 0) and util.is_internal_promotion(to_name, cname):
                continue
            pid = d["pid"]
            age = d.get("age")
            mv = d.get("mv_at")
            to_cid = d.get("counterpart_club_id")
            is_free = bool(fee.get("free")) or (fee_known and fee_eur == 0)
            is_release = to_cid in ds.NON_SALE_CLUB_IDS
            if lg:
                club_leagues[cid].append(lg)

            # 1. Paid market sale
            if fee_known and fee_eur and fee_eur > 0 and not is_release:
                sc = _sale_exec_score(fee_eur, mv)
                ref_cost = max(float(fee_eur), float(mv or 0))
                w = bl.ex_ante_weight(int(ref_cost), True, mv, lg or "")
                # Confirmed academy promotion (explicitly promoted from club's own youth/B team
                # in 2019..last_season) vs broader homegrown/pre-2019-squad heuristic.
                is_confirmed_academy = pid in promos.get(cid, set())
                is_homegrown_or_pre2019 = bool(
                    is_confirmed_academy
                    or (pid not in paid_in.get(cid, set()) and (age is not None and age <= 23))
                )
                rec = {
                    "club_id": cid, "club": cname, "league": lg,
                    "season": season, "season_label": util.season_label(season),
                    "window": window, "pid": pid, "name": d.get("name", ""),
                    "group": d.get("group", "MID"), "age": age,
                    "to_club": to_name or to_cid or "",
                    "fee_eur": int(fee_eur), "mv_at_sale": mv,
                    "vs_mv_eur": (int(fee_eur) - int(mv)) if mv else None,
                    "sale_score": sc, "weight": w,
                    "is_confirmed_academy": is_confirmed_academy,
                    "is_academy": is_homegrown_or_pre2019, "kind": "sale",
                }
                sales.append(rec)
                by_club_items[cid].append(rec)
                by_win_items[(cid, season, window)].append(rec)
                continue

            # 2. Prime-age Bosman / release asset leakage
            if (is_free or is_release) and mv and mv >= BOSMAN_LEAK_MIN_MV:
                if age is not None and age <= BOSMAN_LEAK_MAX_AGE and age >= 18:
                    l_score = _bosman_leak_score(mv) if mv >= BOSMAN_SCORE_MIN_MV else None
                    w = bl.ex_ante_weight(mv, True, mv, lg or "") * BOSMAN_LEAK_WEIGHT_SCALE
                    leak = {
                        "club_id": cid, "club": cname, "league": lg,
                        "season": season, "season_label": util.season_label(season),
                        "window": window, "pid": pid, "name": d.get("name", ""),
                        "group": d.get("group", "MID"), "age": age,
                        "to_club": to_name or ("Released" if is_release else ""),
                        "mv_lost_eur": int(mv),
                        "sale_score": l_score, "weight": w, "kind": "bosman_leak",
                    }
                    leaks.append(leak)
                    by_club_leaks[cid].append(leak)
                    by_win_leaks[(cid, season, window)].append(leak)

    # League selling priors & EB k (within-league demeaned variance components)
    lg_acc: dict[str, list[float]] = {}
    all_scored_by_club: dict[str, list[tuple[float, float, str]]] = collections.defaultdict(list)
    for rec in sales:
        if rec["sale_score"] is not None and rec["league"]:
            a = lg_acc.setdefault(rec["league"], [0.0, 0.0])
            a[0] += rec["sale_score"] * rec["weight"]
            a[1] += rec["weight"]
            all_scored_by_club[rec["club_id"]].append((rec["sale_score"], rec["weight"], rec["league"]))
    for lk in leaks:
        if lk["sale_score"] is not None and lk["league"]:
            a = lg_acc.setdefault(lk["league"], [0.0, 0.0])
            a[0] += lk["sale_score"] * lk["weight"]
            a[1] += lk["weight"]
            all_scored_by_club[lk["club_id"]].append((lk["sale_score"], lk["weight"], lk["league"]))

    lg_priors = {lg: round(num / den, 3) for lg, (num, den) in lg_acc.items() if den > 0}
    groups_for_k = [
        [sc - lg_priors.get(lg, 5.0) for sc, _w, lg in vals]
        for vals in all_scored_by_club.values() if len(vals) >= 5
    ]
    k_sell = round(stats.estimate_shrinkage_k(groups_for_k, default=15.0), 1)

    # Per-club rollups
    all_cids = sorted(set(by_club_items) | set(by_club_leaks))
    by_club: dict[str, dict] = {}
    club_rows: list[dict] = []
    for cid in all_cids:
        c_sales = by_club_items.get(cid, [])
        c_leaks = by_club_leaks.get(cid, [])
        lgs = club_leagues.get(cid, [])
        lg = max(set(lgs), key=lgs.count) if lgs else None
        rev_m = round(sum(r["fee_eur"] for r in c_sales) / 1e6, 1)
        with_mv = [r for r in c_sales if r.get("mv_at_sale")]
        tot_fee_mv = sum(r["fee_eur"] for r in with_mv)
        tot_mv = sum(r["mv_at_sale"] for r in with_mv)
        prem_pct = round(100.0 * (tot_fee_mv - tot_mv) / tot_mv, 1) if tot_mv > 0 else None
        acad_m = round(sum(r["fee_eur"] for r in c_sales if r["is_academy"]) / 1e6, 1)
        conf_acad_m = round(sum(r["fee_eur"] for r in c_sales if r.get("is_confirmed_academy")) / 1e6, 1)
        leak_m = round(sum(r["mv_lost_eur"] for r in c_leaks) / 1e6, 1)

        scored = [(r["sale_score"], r["weight"]) for r in c_sales if r["sale_score"] is not None] + \
                 [(r["sale_score"], r["weight"]) for r in c_leaks if r["sale_score"] is not None]
        if scored:
            num = sum(sc * w for sc, w in scored)
            den = sum(w for _, w in scored)
            raw_sc = round(num / den, 3) if den > 0 else None
            neff = stats.effective_n([w for _, w in scored])
            shr_sc = stats.shrink(raw_sc, neff, lg_priors.get(lg), k_sell)
        else:
            raw_sc = shr_sc = None

        row = {
            "club_id": cid, "club": ds.club_name.get(cid, cid), "league": lg,
            "n_sales": len(c_sales),
            "sales_revenue_m": rev_m,
            "sale_premium_pct": prem_pct,
            "academy_sales_m": acad_m,
            "confirmed_academy_sales_m": conf_acad_m,
            "n_bosman_leaks": len(c_leaks),
            "bosman_leakage_m": leak_m,
            "selling_score": raw_sc,
            "selling_score_shrunk": shr_sc,
            "selling_excess": (round(shr_sc - lg_priors[lg], 3)
                               if (shr_sc is not None and lg in lg_priors) else None),
        }
        by_club[cid] = row
        club_rows.append(row)

    club_rows.sort(key=lambda r: -(r["selling_score_shrunk"] or 0.0))

    # Per-window outbound summary
    by_window: dict[tuple[str, int, str], dict] = {}
    for key in set(by_win_items) | set(by_win_leaks):
        ws = by_win_items.get(key, [])
        wl = by_win_leaks.get(key, [])
        scored = [(r["sale_score"], r["weight"]) for r in ws if r["sale_score"] is not None] + \
                 [(r["sale_score"], r["weight"]) for r in wl if r["sale_score"] is not None]
        raw_sc = (round(sum(sc * w for sc, w in scored) / sum(w for _, w in scored), 3)
                  if scored else None)
        by_window[key] = {
            "n_sales": len(ws),
            "sales_revenue_m": round(sum(r["fee_eur"] for r in ws) / 1e6, 2),
            "bosman_leakage_m": round(sum(r["mv_lost_eur"] for r in wl) / 1e6, 2),
            "selling_score": raw_sc,
        }

    return {
        "sales": sales,
        "bosman_leaks": leaks,
        "by_club": club_rows,
        "by_club_map": by_club,
        "by_window_map": by_window,
        "league_priors": lg_priors,
        "shrinkage_k": k_sell,
        "total_sales_bn": round(sum(r["fee_eur"] for r in sales) / 1e9, 2),
        "total_bosman_leakage_bn": round(sum(r["mv_lost_eur"] for r in leaks) / 1e9, 2),
    }
