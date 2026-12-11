"""Pure (Streamlit-free) helpers that turn Dual-Axis analysis results into tidy
DataFrames for the app, plus a sub-second precomputed artifact loader."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

from .dataset import Dataset
from .http import DATA_DIR

OUT_DIR = DATA_DIR / "output"
_FTW_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _FTW_DIR.parent
_PIPELINE_FILES: tuple[Path, ...] = (
    _ROOT_DIR / "config.py",
    *(_FTW_DIR / name for name in (
        "analyze.py", "appdata.py", "baselines.py", "classify.py", "dataset.py",
        "models.py", "outbound.py", "problems.py", "report.py", "scoring.py",
        "stats.py", "util.py", "validity.py",
    )),
)


def pipeline_code_fingerprint() -> str:
    """SHA-256 digest of all scoring/analysis/reporting source files (<0.5ms)."""
    h = hashlib.sha256()
    for p in _PIPELINE_FILES:
        if p.exists():
            h.update(p.name.encode("utf-8"))
            h.update(b"\0")
            h.update(p.read_bytes().replace(b"\r\n", b"\n"))
            h.update(b"\0")
    return h.hexdigest()[:16]


def cache_signature(out_dir: Path = OUT_DIR, dataset_path: Path | None = None) -> str:
    """Cache-busting key for Streamlit `@st.cache_resource` covering code, dataset & outputs."""
    from . import collect

    ds_path = dataset_path or collect.DATASET_PATH
    parts = [pipeline_code_fingerprint()]
    if ds_path.exists():
        st = ds_path.stat()
        parts.append(f"ds:{st.st_mtime_ns}:{st.st_size}")
    for name in ("windows.json", "rollups.json", "validity.json", "app_extras.json"):
        p = out_dir / name
        if p.exists():
            st = p.stat()
            parts.append(f"{name}:{st.st_mtime_ns}:{st.st_size}")
    return "|".join(parts)


def signings_df(results: dict, ds: Dataset | None = None) -> pd.DataFrame:
    """One row per scored permanent signing, with parent-window metadata flattened in."""
    rows = []
    for w in results["windows"]:
        for s in w["signings"]:
            b = s.get("breakdown") or {}
            rows.append({
                "club_id": w["club_id"], "club": w["club"], "league": w["league"],
                "season": w["season"], "season_label": w["season_label"],
                "window": w["window"], "is_mature": bool(s.get("is_mature", w.get("is_mature", True))),
                "pid": s["pid"], "player": s["name"], "age": s.get("age"),
                "group": s["group"], "type": s["type"], "weight": s["weight"],
                "stitched_loan": bool(s.get("stitched_loan")),
                "loan_fee_eur": s.get("loan_fee_eur") or 0,
                "successful_seasons": s.get("successful_seasons"),
                "cumulative_impact": s.get("cumulative_impact") or 0.0,
                "spell_status": s.get("spell_status", "active"),
                "loan_out_seasons": s.get("loan_out_seasons") or 0,
                "labels": ", ".join(s.get("labels", [])),
                "fee_eur": s.get("fee_eur"), "is_free": s.get("is_free"),
                "mv_at_purchase": s.get("mv_at_purchase"),
                "from_club": s.get("from_club"),
                "sold": bool(s.get("sold")), "sale_fee_eur": s.get("sale_fee_eur"),
                "net_value_eur": s.get("net_value_eur"),
                "seasons_evaluated": s.get("seasons_evaluated"),
                "rating": s.get("rating"),
                "sporting": s.get("sporting_rating"),
                "sporting_unadj": s.get("sporting_unadjusted"),
                "financial": s.get("financial_rating"),
                "injury_games_missed": s.get("injury_games_missed") or 0,
                "injury_days": s.get("injury_days") or 0,
                "used_allcomp": bool(s.get("used_allcomp")),
                "fee_confidence": s.get("fee_confidence", "known"),
                "financial_confidence": s.get("financial_confidence", "high"),
                "sc_avail": b.get("availability"),
                "sc_quality_z": b.get("quality_z"),
                "sc_asset_ret": b.get("asset_return"),
                "sc_mv_traj": b.get("mv_trajectory"),
                "sc_purchase_eff": b.get("purchase_eff"),
                "season_evals": s.get("season_evals", []),
            })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["fee_m"] = pd.to_numeric(df["fee_eur"], errors="coerce").fillna(0.0) / 1e6
        df["sale_m"] = pd.to_numeric(df["sale_fee_eur"], errors="coerce").fillna(0.0) / 1e6
        df["mv_m"] = pd.to_numeric(df["mv_at_purchase"], errors="coerce").fillna(0.0) / 1e6
        df["net_value_m"] = pd.to_numeric(df["net_value_eur"], errors="coerce") / 1e6
        df["profit_m"] = df.apply(
            lambda r: (r["sale_m"] - r["fee_m"])
            if (r["sold"] and pd.notna(r["fee_eur"]) and pd.notna(r["sale_fee_eur"]))
            else None, axis=1)
    return df


def loans_df(results: dict, ds: Dataset | None = None) -> pd.DataFrame:
    """One row per standalone incoming loan (supports both Signing objects & precomputed dicts)."""
    raw_loans = results.get("loans", [])
    if not raw_loans:
        return pd.DataFrame()
    if isinstance(raw_loans[0], dict):
        return pd.DataFrame(raw_loans)
    rows = []
    for ln in raw_loans:
        b = getattr(ln, "_breakdown", {}) or {}
        cname = ds.club_name.get(ln.club_id, ln.club_id) if ds else ln.club_id
        from_c = ds.club_name.get(ln.from_club_id or "", ln.from_club_id or "") if ds else (ln.from_club_id or "")
        rows.append({
            "club_id": ln.club_id,
            "club": cname,
            "league": ln.league,
            "season": ln.season,
            "season_label": f"{ln.season % 100:02d}/{(ln.season + 1) % 100:02d}",
            "window": ln.window,
            "is_mature": bool(ln.is_mature),
            "pid": ln.pid,
            "player": ln.name,
            "age": ln.age_at_signing,
            "group": ln.group,
            "fee_eur": ln.fee_eur,
            "mv_at_purchase": ln.mv_at_purchase,
            "from_club": from_c,
            "injury_games_missed": ln.injury_games_missed,
            "rating": ln.overall_rating,
            "sporting": ln.sporting_rating,
            "loan_eff": ln.financial_rating,
            "sc_avail": b.get("availability"),
            "sc_quality_z": b.get("quality_z"),
        })
    return pd.DataFrame(rows)


def outbound_sales_df(results: dict) -> pd.DataFrame:
    """One row per disclosed permanent outbound sale."""
    sales = (results.get("outbound") or {}).get("sales", [])
    df = pd.DataFrame(sales) if sales else pd.DataFrame()
    if not df.empty and "is_mature" not in df.columns and "season" in df.columns:
        max_s = int(df["season"].max())
        df["is_mature"] = df["season"] <= (max_s - 2)
    return df


def bosman_leaks_df(results: dict) -> pd.DataFrame:
    """One row per prime-age Bosman free exit / release (age <= 29, MV >= €2m)."""
    leaks = (results.get("outbound") or {}).get("bosman_leaks", [])
    df = pd.DataFrame(leaks) if leaks else pd.DataFrame()
    if not df.empty and "is_mature" not in df.columns and "season" in df.columns:
        max_s = int(df["season"].max())
        df["is_mature"] = df["season"] <= (max_s - 2)
    return df


def windows_df(results: dict) -> pd.DataFrame:
    rows = []
    for w in results["windows"]:
        shr = w.get("window_rating_shrunk")
        lp = w.get("league_prior")
        w_exc = round(shr - lp, 3) if (shr is not None and lp is not None) else None
        rows.append({
            "club_id": w["club_id"], "club": w["club"], "league": w["league"],
            "season": w["season"], "season_label": w["season_label"],
            "window": w["window"], "is_mature": bool(w.get("is_mature", True)),
            "formation": w.get("formation") or "—",
            "n_signings": w["n_signings"],
            "n_starter": w["n_starter"], "n_rotation": w["n_rotation"],
            "window_rating": w["window_rating"],
            "window_rating_shrunk": shr,
            "window_excess": w_exc,
            "league_prior": lp,
            "sporting_rating": w.get("sporting_rating"),
            "sporting_shrunk": w.get("sporting_shrunk"),
            "financial_rating": w.get("financial_rating"),
            "financial_shrunk": w.get("financial_shrunk"),
            "net_value_m": w.get("net_value_m"),
            "n_sales": w.get("n_sales", 0),
            "sales_revenue_m": w.get("sales_revenue_m", 0.0),
            "bosman_leakage_m": w.get("bosman_leakage_m", 0.0),
            "selling_score": w.get("selling_score"),
            "problems": ", ".join(w["problems"]),
            "problems_addressed": ", ".join(w["problems_addressed"]),
            "problems_unaddressed": ", ".join(w["problems_unaddressed"]),
            "chronic": ", ".join(w["chronic_unaddressed"]),
            "problem_resolution": w["problem_resolution"],
            "window_grade": w["window_grade"],
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["order"] = df["season"] + df["window"].map({"summer": 0.0, "winter": 0.5})
    return df


def club_index(results: dict, ds: Dataset | None = None) -> pd.DataFrame:
    """One row per club: Dual-Axis shrunk, within-league excess, mature, outbound & loan stats."""
    leagues: dict[str, set] = {}
    if results.get("signings"):
        for s in results["signings"]:
            lg = s.get("league") if isinstance(s, dict) else getattr(s, "league", None)
            cid = s.get("club_id") if isinstance(s, dict) else getattr(s, "club_id", None)
            if lg and cid:
                leagues.setdefault(cid, set()).add(lg)
    else:
        for w in results.get("windows", []):
            if w.get("league") and w.get("club_id"):
                leagues.setdefault(w["club_id"], set()).add(w["league"])

    keep = (
        "lo", "hi", "rank_lo", "rank_hi", "excess_rank_lo", "excess_rank_hi",
        "league_rank_lo", "league_rank_hi",
        "hit_rate", "quality_given_hit", "median",
        "rating_excess", "sporting", "sporting_shrunk", "sporting_excess",
        "financial", "financial_shrunk", "financial_excess",
        "cumulative_impact", "net_value_m",
        "mature_n", "mature_rating", "mature_rating_shrunk",
        "mature_sporting_shrunk", "mature_financial_shrunk", "mature_excess",
        "mature_sporting_excess", "mature_financial_excess",
        "mature_net_value_m", "mature_hit_rate", "mature_total_window_score",
        "n_sales", "sales_revenue_m", "sale_premium_pct", "academy_sales_m",
        "n_bosman_leaks", "bosman_leakage_m", "selling_score", "selling_score_shrunk",
        "selling_excess", "total_window_score",
        "n_loans", "loan_rating", "loan_sporting",
    )
    rows = []
    for r in results["rollups"]["by_club"]:
        cid = r["club_id"]
        lgs = r.get("leagues") or sorted(leagues.get(cid, [])) or ([r["league"]] if r.get("league") else [])
        row = {
            "club_id": cid, "club": r["club"],
            "leagues": ", ".join(lgs),
            "n_signings": r["n_signings"], "rating": r["rating"],
            "rating_shrunk": r["rating_shrunk"],
        }
        row.update({key: r.get(key) for key in keep})
        hr = row.get("hit_rate")
        mhr = row.get("mature_hit_rate")
        row["hit_rate_pct"] = round(float(hr) * 100.0, 1) if hr is not None and pd.notna(hr) else None
        row["mature_hit_rate_pct"] = round(float(mhr) * 100.0, 1) if mhr is not None and pd.notna(mhr) else None
        rows.append(row)
    df = pd.DataFrame(rows).sort_values("rating_shrunk", ascending=False).reset_index(drop=True)
    df["rank"] = df["rating_shrunk"].rank(ascending=False, method="min").astype("Int64")
    if "rating_excess" in df.columns and df["rating_excess"].notna().any():
        df["excess_rank"] = df["rating_excess"].rank(ascending=False, method="min").astype("Int64")
    else:
        df["excess_rank"] = df["rank"]
    return df


def club_problem_summary(wdf: pd.DataFrame, club_id: str) -> dict:
    sub = wdf[wdf["club_id"] == club_id]
    flagged = addressed = chronic = 0
    for _, r in sub.iterrows():
        probs = [p for p in r["problems"].split(", ") if p]
        addr = [p for p in r["problems_addressed"].split(", ") if p]
        chro = [p for p in r["chronic"].split(", ") if p]
        flagged += len(probs)
        addressed += len(addr)
        chronic += len(chro)
    return {"flagged": flagged, "addressed": addressed, "chronic": chronic}


def load_app_bundle(
    out_dir: Path = OUT_DIR,
    dataset_path: Path | None = None,
    *,
    expected_fingerprint: str | None = None,
):
    """Load precomputed outputs in <0.5s when fresh vs BOTH dataset & pipeline code,
    else fall back to live analyze() + validity.run()."""
    from . import analyze as analyze_mod, collect, validity

    ds_path = dataset_path or collect.DATASET_PATH
    cur_fp = expected_fingerprint or pipeline_code_fingerprint()
    req_files = [
        out_dir / "windows.json",
        out_dir / "rollups.json",
        out_dir / "validity.json",
        out_dir / "app_extras.json",
    ]
    can_fast = all(p.exists() for p in req_files)
    if can_fast and ds_path.exists():
        ds_mtime = ds_path.stat().st_mtime
        if any(p.stat().st_mtime < ds_mtime - 1.0 for p in req_files):
            can_fast = False

    extras: dict = {}
    if can_fast:
        with open(out_dir / "app_extras.json", encoding="utf-8") as f:
            extras = json.load(f)
        if extras.get("code_fingerprint") != cur_fp:
            can_fast = False

    if can_fast:
        with open(out_dir / "windows.json", encoding="utf-8") as f:
            windows = json.load(f)
        with open(out_dir / "rollups.json", encoding="utf-8") as f:
            rollups = json.load(f)
        with open(out_dir / "validity.json", encoding="utf-8") as f:
            val = json.load(f)

        results = {
            "windows": windows,
            "signings": [],
            "loans": extras.get("loans", []),
            "outbound": {
                "sales": extras.get("sales", []),
                "bosman_leaks": extras.get("bosman_leaks", []),
            },
            "rollups": rollups,
            "league_priors": rollups.get("league_priors", {}),
            "league_priors_sporting": rollups.get("league_priors_sporting", {}),
            "league_priors_financial": rollups.get("league_priors_financial", {}),
            "shrinkage_k": rollups.get("shrinkage_k"),
            "shrinkage_k_sporting": rollups.get("shrinkage_k_sporting"),
            "shrinkage_k_financial": rollups.get("shrinkage_k_financial", None),
        }
        sdf = signings_df(results)
        ldf = loans_df(results)
        odf = outbound_sales_df(results)
        bdf = bosman_leaks_df(results)
        wdf = windows_df(results)
        clubs = club_index(results)
        return results, sdf, ldf, odf, bdf, wdf, clubs, val, "precomputed"

    ds = collect.load_dataset(ds_path)
    if ds is None:
        return None
    results = analyze_mod.analyze(ds, log=lambda *a, **k: None)
    sdf = signings_df(results, ds)
    ldf = loans_df(results, ds)
    odf = outbound_sales_df(results)
    bdf = bosman_leaks_df(results)
    wdf = windows_df(results)
    clubs = club_index(results, ds)
    val = validity.run(ds, results, log=lambda *a, **k: None)
    return results, sdf, ldf, odf, bdf, wdf, clubs, val, "live"
