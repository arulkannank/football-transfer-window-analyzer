"""External validity — does recruitment quality track league results?

Separates two distinct, transparently labeled empirical checks:
  1. Contemporaneous / multi-year spell validity (full-spell score vs club finish):
     - Raw Spearman association vs league position & YoY position change.
     - Controlled Pooled OLS (spend + prior position + league FE, club-clustered CR1 SEs).
     - Within-club Fixed Effects (does a club finish higher in years it recruits better?).
  2. Strict Out-of-Time Validity (ZERO FUTURE LEAKAGE):
     - Re-scores every season-y signing strictly using information available at the end
       of season y (`as_of_season=y`: no y+1 ratings, no y+1 MVs, no future sales).
     - Tests next-season (t+1, t+2, t+3) PPG & position under two specifications:
         a) Pre-window baseline control (`PPG_{y-1}` + spend + league FE): avoids
            post-treatment collider bias from controlling for `PPG_y`.
         b) Strict incremental control (`PPG_y` + spend + league FE): tests whether
            year-1 scores predict *additional* improvement above season y (reported
            honestly even when null).
     - Runs a 100-shuffle within-(league, season) permutation placebo test on the
       leak-free `<= y` out-of-time score.
"""
from __future__ import annotations

import copy
import math
from collections import defaultdict

import numpy as np

from . import analyze as A, baselines as B, scoring, stats
from .dataset import Dataset


def _league_dummies(rows: list) -> np.ndarray:
    leagues = sorted({r["league"] for r in rows if r.get("league")})
    if len(leagues) <= 1:
        return np.empty((len(rows), 0), float)
    cols = [[1.0 if r.get("league") == lg else 0.0 for r in rows] for lg in leagues[1:]]
    return np.column_stack(cols)


def _horizon_reg(rows: list, key: str, target_col: str, base_col: str) -> dict:
    rs = [r for r in rows if r.get(target_col) is not None and r.get(base_col) is not None
          and r.get(key) is not None]
    if len(rs) < 30:
        return {}
    y = np.array([r[target_col] for r in rs], float)
    rec = np.array([r[key] for r in rs], float)
    sp = np.array([r["log_spend"] for r in rs], float)
    base = np.array([r[base_col] for r in rs], float)
    cl = np.array([r["club_id"] for r in rs])
    lg = _league_dummies(rs)
    X = np.column_stack([np.ones(len(rs)), rec, sp, base, lg]) if lg.shape[1] else \
        np.column_stack([np.ones(len(rs)), rec, sp, base])
    b, se, t = stats.ols_cluster(y, X, cl)
    return {
        "n": len(rs),
        "beta": round(float(b[1]), 4),
        "se": round(float(se[1]), 4),
        "t": round(float(t[1]), 2),
    }


def _placebo_reg(rows: list, key: str, target_col: str, base_col: str,
                 real_t: float | None, n_perm: int = 100, seed: int = 42) -> dict:
    """Permute `key` within each (league, season) cell and re-run the out-of-time OLS."""
    rs = [r for r in rows if r.get(target_col) is not None and r.get(base_col) is not None
          and r.get(key) is not None]
    if len(rs) < 30 or real_t is None or math.isnan(real_t):
        return {}
    y = np.array([r[target_col] for r in rs], float)
    rec = np.array([r[key] for r in rs], float)
    sp = np.array([r["log_spend"] for r in rs], float)
    base = np.array([r[base_col] for r in rs], float)
    cl = np.array([r["club_id"] for r in rs])
    lg = _league_dummies(rs)
    cells: dict[tuple, list[int]] = defaultdict(list)
    for i, r in enumerate(rs):
        cells[(r["league"], r["season"])].append(i)
    cell_idx = [np.array(idxs, int) for idxs in cells.values() if len(idxs) >= 2]

    rng = np.random.default_rng(seed)
    ts = np.empty(n_perm, float)
    for p in range(n_perm):
        perm = rec.copy()
        for idxs in cell_idx:
            perm[idxs] = rng.permutation(perm[idxs])
        Xp = np.column_stack([np.ones(len(rs)), perm, sp, base, lg]) if lg.shape[1] else \
            np.column_stack([np.ones(len(rs)), perm, sp, base])
        _, _, tp = stats.ols_cluster(y, Xp, cl)
        ts[p] = float(tp[1]) if not np.isnan(tp[1]) else 0.0
    p_emp = float((np.sum(ts >= real_t) + 1) / (n_perm + 1))
    return {
        "n_perm": n_perm,
        "placebo_mean_t": round(float(np.mean(ts)), 2),
        "placebo_sd_t": round(float(np.std(ts)), 2),
        "perm_p_value": round(p_emp, 3),
    }


def _contemporaneous_for(rows: list, key: str) -> dict:
    """In-sample / contemporaneous validity (full-spell score vs club finish)."""
    rs = [r for r in rows if r.get("prev_position") is not None and r.get(key) is not None]
    if len(rs) < 30:
        return {}
    y = np.array([r["position"] for r in rs], float)
    rec = np.array([r[key] for r in rs], float)
    spend = np.array([r["log_spend"] for r in rs], float)
    prev = np.array([r["prev_position"] for r in rs], float)
    clusters = np.array([r["club_id"] for r in rs])
    out: dict = {"n": len(rs)}

    lg_fe = _league_dummies(rs)
    X = np.column_stack([np.ones(len(rs)), rec, spend, prev, lg_fe]) if lg_fe.shape[1] else \
        np.column_stack([np.ones(len(rs)), rec, spend, prev])
    beta, se, t = stats.ols_cluster(y, X, clusters)
    out["pooled_beta"] = round(float(beta[1]), 3)
    out["pooled_se"] = round(float(se[1]), 3)
    out["pooled_t"] = round(float(t[1]), 2)

    yd = stats.demean_by(y, clusters)
    recd = stats.demean_by(rec, clusters)
    spd = stats.demean_by(spend, clusters)
    bf, sf, tf = stats.ols_cluster(yd, np.column_stack([recd, spd]), clusters)
    out["fe_beta"] = round(float(bf[0]), 3)
    out["fe_se"] = round(float(sf[0]), 3)
    out["fe_t"] = round(float(tf[0]), 2)
    return out


def _oot_for(rows: list, key: str, *, run_placebo: bool = False) -> dict:
    """Strict leak-free out-of-time regressions using `<= y` scores ONLY."""
    out: dict = {}
    # A. Pre-window baseline control (PPG_{y-1} / pos_{y-1}) — avoids post-treatment collider
    pre_pos = _horizon_reg(rows, key, "next_position", "prev_position")
    pre_ppg = _horizon_reg(rows, key, "next_ppg", "prev_ppg")
    pre_t2 = _horizon_reg(rows, key, "t2_ppg", "prev_ppg")
    pre_t3 = _horizon_reg(rows, key, "t3_ppg", "prev_ppg")
    if pre_pos:
        out["pre_t1_pos_n"] = pre_pos["n"]
        out["pre_t1_pos_beta"] = round(pre_pos["beta"], 3)
        out["pre_t1_pos_t"] = pre_pos["t"]
    if pre_ppg:
        out["pre_t1_ppg_n"] = pre_ppg["n"]
        out["pre_t1_ppg_beta"] = pre_ppg["beta"]
        out["pre_t1_ppg_se"] = pre_ppg["se"]
        out["pre_t1_ppg_t"] = pre_ppg["t"]
    if pre_t2:
        out["pre_t2_ppg_beta"] = pre_t2["beta"]
        out["pre_t2_ppg_t"] = pre_t2["t"]
    if pre_t3:
        out["pre_t3_ppg_beta"] = pre_t3["beta"]
        out["pre_t3_ppg_t"] = pre_t3["t"]

    # B. Strict incremental control (PPG_y / pos_y) — tests ADDITIONAL gain in y+1 above y
    inc_pos = _horizon_reg(rows, key, "next_position", "position")
    inc_ppg = _horizon_reg(rows, key, "next_ppg", "ppg")
    inc_t2 = _horizon_reg(rows, key, "t2_ppg", "ppg")
    inc_t3 = _horizon_reg(rows, key, "t3_ppg", "ppg")
    if inc_pos:
        out["inc_t1_pos_n"] = inc_pos["n"]
        out["inc_t1_pos_beta"] = round(inc_pos["beta"], 3)
        out["inc_t1_pos_t"] = inc_pos["t"]
    if inc_ppg:
        out["inc_t1_ppg_n"] = inc_ppg["n"]
        out["inc_t1_ppg_beta"] = inc_ppg["beta"]
        out["inc_t1_ppg_se"] = inc_ppg["se"]
        out["inc_t1_ppg_t"] = inc_ppg["t"]
    if inc_t2:
        out["inc_t2_ppg_beta"] = inc_t2["beta"]
        out["inc_t2_ppg_t"] = inc_t2["t"]
    if inc_t3:
        out["inc_t3_ppg_beta"] = inc_t3["beta"]
        out["inc_t3_ppg_t"] = inc_t3["t"]

    # C. Backwards pre-trend check (PPG_{y-1} controlling for PPG_{y-2}) — tests whether
    #    season-y scores spuriously "predict" performance BEFORE the signings arrived
    back_ppg = _horizon_reg(rows, key, "prev_ppg", "prev2_ppg")
    if back_ppg:
        out["back_tm1_ppg_n"] = back_ppg["n"]
        out["back_tm1_ppg_beta"] = back_ppg["beta"]
        out["back_tm1_ppg_se"] = back_ppg["se"]
        out["back_tm1_ppg_t"] = back_ppg["t"]

    if run_placebo and pre_ppg:
        out["placebo_pre"] = _placebo_reg(rows, key, "next_ppg", "prev_ppg", pre_ppg["t"])
    if run_placebo and inc_ppg:
        out["placebo_inc"] = _placebo_reg(rows, key, "next_ppg", "ppg", inc_ppg["t"])
    return out


def _as_of_club_season_scores(ds: Dataset, signings: list, bl: B.Baselines) -> dict[tuple[str, int], dict]:
    """Re-score each signing strictly using information available at end of `sg.season`."""
    last_s = max(ds.seasons) if ds.seasons else 2025
    acc: dict[tuple[str, int], list[tuple[float | None, float | None, float | None, float]]] = defaultdict(list)
    for sg in signings:
        sg_y = copy.copy(sg)
        scoring.score_signing(ds, sg_y, last_s, baselines=bl, as_of_season=sg.season)
        acc[(sg.club_id, sg.season)].append(
            (sg_y.overall_rating, sg_y.sporting_rating, sg_y.financial_rating, sg_y.weight)
        )

    def _wm(items, idx):
        num = sum(x[idx] * x[3] for x in items if x[idx] is not None)
        den = sum(x[3] for x in items if x[idx] is not None)
        return round(num / den, 3) if den > 0 else None

    return {
        key: {"comp": _wm(items, 0), "sport": _wm(items, 1), "fin": _wm(items, 2)}
        for key, items in acc.items()
    }


def _ppg_of(st: dict | None) -> float | None:
    if not st or st.get("points") is None or not st.get("played"):
        return None
    return round(st["points"] / st["played"], 3)


def run(ds: Dataset, results: dict | None = None, log=print) -> dict:
    results = results or A.analyze(ds, log=lambda *a, **k: None, bootstrap=False)
    bl = B.compute(ds)
    as_of_map = _as_of_club_season_scores(ds, results["signings"], bl)

    spend = defaultdict(float)
    for (cid, season, _w), tr in ds.transfers.items():
        for a in tr.get("arrivals", []):
            fee = a.get("fee", {})
            if not fee.get("loan") and fee.get("known") and fee.get("eur"):
                spend[(cid, season)] += fee["eur"]

    rows = []
    for r in results["rollups"]["by_club_season"]:
        cid, y = r["club_id"], r["season"]
        now = ds.standings.get((cid, y))
        prev = ds.standings.get((cid, y - 1))
        prev2 = ds.standings.get((cid, y - 2))
        nxt = ds.standings.get((cid, y + 1))
        t2 = ds.standings.get((cid, y + 2))
        t3 = ds.standings.get((cid, y + 3))
        if not now or now.get("position") is None or r["rating"] is None:
            continue
        change = (prev["position"] - now["position"]) if (prev and prev.get("position")) else None
        ao = as_of_map.get((cid, y), {})
        rows.append({
            "club": r["club"], "club_id": cid, "season": r["season_label"], "league": r["league"],
            "recruitment": r["rating"],
            "sporting": r.get("sporting"),
            "financial": r.get("financial"),
            # Strictly leak-free <= y scores (for out-of-time regressions)
            "as_of_comp": ao.get("comp"),
            "as_of_sport": ao.get("sport"),
            "as_of_fin": ao.get("fin"),
            "n_signings": r["n_signings"],
            "position": now["position"], "points": now.get("points"),
            "ppg": _ppg_of(now),
            "prev_position": prev["position"] if (prev and prev.get("position")) else None,
            "prev_ppg": _ppg_of(prev),
            "prev2_ppg": _ppg_of(prev2),
            "next_position": nxt["position"] if (nxt and nxt.get("position")) else None,
            "next_ppg": _ppg_of(nxt),
            "t2_ppg": _ppg_of(t2),
            "t3_ppg": _ppg_of(t3),
            "pos_change": change,
            "log_spend": math.log1p(spend.get((cid, y), 0.0) / 1e6),
        })

    rec = [r["recruitment"] for r in rows]
    pos = [r["position"] for r in rows]
    ch_rows = [r for r in rows if r["pos_change"] is not None]
    reg_comp = _contemporaneous_for(rows, "recruitment")
    reg_sport = _contemporaneous_for(rows, "sporting")
    reg_fin = _contemporaneous_for(rows, "financial")

    oot_comp = _oot_for(rows, "as_of_comp", run_placebo=True)
    oot_sport = _oot_for(rows, "as_of_sport")
    oot_fin = _oot_for(rows, "as_of_fin")

    conclusion = (
        "These scores measure how well a club's signings played and held value once signed; "
        "they do not forecast extra league-table gains in future seasons beyond current form."
    )
    out = {
        "n": len(rows),
        "corr_recruitment_vs_position": stats.spearman(rec, pos),
        "corr_recruitment_vs_improvement": stats.spearman(
            [r["recruitment"] for r in ch_rows], [r["pos_change"] for r in ch_rows]),
        "corr_sporting_vs_position": stats.spearman(
            [r["sporting"] for r in rows if r["sporting"] is not None],
            [r["position"] for r in rows if r["sporting"] is not None]),
        "corr_financial_vs_position": stats.spearman(
            [r["financial"] for r in rows if r["financial"] is not None],
            [r["position"] for r in rows if r["financial"] is not None]),
        "n_improvement": len(ch_rows),
        # Contemporaneous / multi-year spell associations
        "regression": reg_comp,
        "regression_sporting": reg_sport,
        "regression_financial": reg_fin,
        # Strictly leak-free out-of-time regressions (info <= y only)
        "oot": oot_comp,
        "oot_sporting": oot_sport,
        "oot_financial": oot_fin,
        "conclusion": conclusion,
        "data": rows,
    }
    pl_pre = oot_comp.get("placebo_pre") or {}
    log(f"  validity (in-sample, n={out['n']}): corr(comp,pos)={out['corr_recruitment_vs_position']} "
        f"| pooled β={reg_comp.get('pooled_beta')} (t={reg_comp.get('pooled_t')}), "
        f"FE β={reg_comp.get('fe_beta')} (t={reg_comp.get('fe_t')})")
    log(f"  validity (strict <=y out-of-time): "
        f"vs pre-window PPG_(y-1): t+1 PPG β={oot_comp.get('pre_t1_ppg_beta')} (t={oot_comp.get('pre_t1_ppg_t')}, "
        f"placebo p={pl_pre.get('perm_p_value')}), t+2 t={oot_comp.get('pre_t2_ppg_t')}, t+3 t={oot_comp.get('pre_t3_ppg_t')} "
        f"| incremental above PPG_y: t+1 PPG β={oot_comp.get('inc_t1_ppg_beta')} (t={oot_comp.get('inc_t1_ppg_t')}) "
        f"| backwards PPG_(y-1)|PPG_(y-2): comp t={oot_comp.get('back_tm1_ppg_t')}, "
        f"sport t={oot_sport.get('back_tm1_ppg_t')}, fin t={oot_fin.get('back_tm1_ppg_t')}")
    return out
