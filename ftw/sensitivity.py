"""Sensitivity & structural ablation analysis for the Dual-Axis rubric.

Tests both threshold perturbations AND genuine structural weighting shifts
(composite Sporting/Financial balance, availability vs quality split, injury relief,
Bosman amortization, minutes rating shrinkage, flop-loan penalty, z-score scaling,
financial log2 span, and noise filter) on both global and within-league-excess ranks.
"""
from __future__ import annotations

from . import analyze as A, scoring, stats
from .dataset import Dataset

# (label, module, attribute, default, [low, high])
PERTURBATIONS = [
    ("Composite Sporting weight", scoring, "COMPOSITE_SPORTING_WEIGHT", 0.60, [0.45, 0.75]),
    ("Sporting availability weight", scoring, "SPORTING_AVAIL_WEIGHT", 0.45, [0.30, 0.60]),
    ("All-comp full-availability bar", scoring, "ALLCOMP_MINUTES_FULL", 0.75, [0.65, 0.85]),
    ("Injury relief fraction", scoring, "INJURY_RELIEF", 0.50, [0.0, 0.75]),
    ("Bosman amortization credit", scoring, "BOSMAN_MAX_CREDIT", 0.80, [0.0, 0.50]),
    ("Rating minutes shrinkage", scoring, "RATING_SHRINK_MINS", 450.0, [0.0, 900.0]),
    ("Flop-loan season weight", scoring, "FLOP_LOAN_WEIGHT", 0.50, [0.0, 1.0]),
    ("Quality z-score span", scoring, "QUALITY_Z_SPAN", 3.5, [2.5, 4.5]),
    ("Financial log2 span", scoring, "LOG2_SPAN", 3.0, [2.0, 4.0]),
    ("Purchase eff span", scoring, "EFF_SPAN", 0.80, [0.60, 1.00]),
    ("Free-transfer MV cost share", scoring, "FREE_MV_COST_SHARE", 0.55, [0.35, 0.75]),
]


def _club_ratings(results: dict, key: str = "rating_shrunk", min_n: int = 10) -> dict:
    return {r["club_id"]: r[key] for r in results["rollups"]["by_club"]
            if r["n_signings"] >= min_n and r.get(key) is not None}


def _top(results: dict, key: str = "rating_excess", n: int = 20) -> list:
    elig = [r for r in results["rollups"]["by_club"]
            if r["n_signings"] >= 10 and r.get(key) is not None]
    elig.sort(key=lambda r: -r[key])
    return [r["club_id"] for r in elig[:n]]


def run(ds: Dataset, log=print) -> dict:
    base = A.analyze(ds, log=lambda *a, **k: None, bootstrap=False)
    base_r = _club_ratings(base, "rating_shrunk")
    base_exc = _club_ratings(base, "rating_excess")
    base_top = set(_top(base, "rating_excess"))
    base_mean = base["rollups"]["overall_rating"]
    rows = []
    for label, mod, name, default, values in PERTURBATIONS:
        for v in values:
            setattr(mod, name, v)
            try:
                res = A.analyze(ds, log=lambda *a, **k: None, bootstrap=False)
            finally:
                setattr(mod, name, default)
            r = _club_ratings(res, "rating_shrunk")
            re = _club_ratings(res, "rating_excess")
            common = [c for c in base_r if c in r]
            rho = stats.spearman([base_r[c] for c in common], [r[c] for c in common]) or 0.0
            common_e = [c for c in base_exc if c in re]
            rho_e = stats.spearman([base_exc[c] for c in common_e], [re[c] for c in common_e]) or 0.0
            overlap = len(base_top & set(_top(res, "rating_excess")))
            rows.append({
                "param": label, "value": v, "default": default,
                "spearman": round(float(rho), 3),
                "spearman_excess": round(float(rho_e), 3),
                "top20_overlap": overlap,
                "mean": res["rollups"]["overall_rating"],
                "mean_delta": round(res["rollups"]["overall_rating"] - base_mean, 3),
            })
            log(f"  {label}={v}: ρ(global)={rho:.3f} ρ(excess)={rho_e:.3f} top20={overlap}/20 "
                f"mean Δ{rows[-1]['mean_delta']:+.3f}")
    return {"baseline_mean": base_mean, "rows": rows}


def write_report(result: dict, path) -> None:
    rows = result["rows"]
    by_param: dict = {}
    for r in rows:
        by_param.setdefault(r["param"], []).append(r)
    lines = ["# Sensitivity & Structural Ablation Analysis", "",
             f"Baseline overall composite mean: **{result['baseline_mean']}/10**. Each structural "
             "weight and calibration parameter is perturbed down and up to verify rank stability "
             "on both global shrunk scores and within-league excess skill.", "",
             "| Parameter | Tested | Spearman ρ (global) | Spearman ρ (excess) | Top-20 excess kept | Mean Δ |",
             "|---|---|---:|---:|---:|---:|"]
    worst = 1.0
    for param, rs in by_param.items():
        for r in rs:
            worst = min(worst, r["spearman"], r.get("spearman_excess", r["spearman"]))
            lines.append(f"| {param} | {r['default']}→{r['value']} | {r['spearman']} "
                         f"| {r.get('spearman_excess', r['spearman'])} "
                         f"| {r['top20_overlap']}/20 | {r['mean_delta']:+} |")
    verdict = ("Rankings are **robust** — every perturbation keeps ρ high."
               if worst >= 0.9 else
               "Rankings are **mostly stable**; watch the lower-ρ structural weights."
               if worst >= 0.8 else
               "Some weights **move the rankings materially** — interpret axis splits separately.")
    lines += ["", f"Lowest Spearman ρ across all perturbations: **{round(worst,3)}**. {verdict}"]
    path.write_text("\n".join(lines), encoding="utf-8")
