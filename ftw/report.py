"""Emit Dual-Axis analysis results as CSV + JSON + readable markdown summary."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import config
from .http import DATA_DIR
from .dataset import Dataset

OUT_DIR = DATA_DIR / "output"
_LEAGUE = {lg.code: lg.name for lg in config.LEAGUES}


def _lg(code) -> str:
    return _LEAGUE.get(code, code)


def _eur(v) -> str:
    if v is None:
        return ""
    sign = "-" if v < 0 else ""
    av = abs(v)
    if av >= 1_000_000:
        return f"{sign}€{av/1_000_000:.1f}m"
    if av >= 1_000:
        return f"{sign}€{av/1_000:.0f}k"
    return f"{sign}€{av}"


def write_all(ds: Dataset, results: dict, out_dir: Path = OUT_DIR,
              validity: dict | None = None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    windows = results["windows"]
    signings = results["signings"]
    loans = results.get("loans", [])
    outb = results.get("outbound") or {}
    rollups = results["rollups"]

    # ---- windows.csv ----
    with open(out_dir / "windows.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["league", "club", "season", "window", "is_mature", "formation",
                    "n_signings", "n_starter", "n_rotation", "window_rating",
                    "sporting_rating", "financial_rating", "window_rating_shrunk",
                    "net_value_m", "n_sales", "sales_revenue_m", "bosman_leakage_m",
                    "selling_score", "problems", "problems_addressed",
                    "problems_unaddressed", "chronic", "problem_resolution", "window_grade"])
        for r in windows:
            w.writerow([_lg(r["league"]), r["club"], r["season_label"], r["window"],
                        r.get("is_mature", True), r.get("formation") or "",
                        r["n_signings"], r["n_starter"], r["n_rotation"],
                        r["window_rating"], r.get("sporting_rating"),
                        r.get("financial_rating"), r.get("window_rating_shrunk"),
                        r.get("net_value_m"), r.get("n_sales", 0),
                        r.get("sales_revenue_m", 0.0), r.get("bosman_leakage_m", 0.0),
                        r.get("selling_score"), "|".join(r["problems"]),
                        "|".join(r["problems_addressed"]), "|".join(r["problems_unaddressed"]),
                        "|".join(r["chronic_unaddressed"]), r["problem_resolution"],
                        r["window_grade"]])

    # ---- signings.csv ----
    with open(out_dir / "signings.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["league", "club", "season", "window", "is_mature", "player", "group",
                    "type", "weight", "stitched_loan", "spell_status", "loan_out_seasons",
                    "successful_seasons", "cumulative_impact", "injury_games_missed",
                    "fee_confidence", "labels", "fee", "mv_at_purchase", "from_club",
                    "sold", "sale_fee", "net_value", "seasons_eval", "rating", "sporting",
                    "sporting_unadj", "financial", "availability", "quality_z",
                    "asset_return", "mv_trajectory", "purchase_eff"])
        for s in signings:
            b = getattr(s, "_breakdown", {}) or {}
            w.writerow([
                _lg(s.league), ds.club_name.get(s.club_id, s.club_id),
                f"{s.season % 100:02d}/{(s.season+1) % 100:02d}", s.window, s.is_mature,
                s.name, s.group, "starter" if s.is_starter_signing else "rotation",
                s.weight, s.stitched_loan, s.spell_status, s.loan_out_seasons,
                s.successful_seasons, s.cumulative_impact, s.injury_games_missed,
                s.financial_confidence, "|".join(s.classification), _eur(s.fee_eur),
                _eur(s.mv_at_purchase),
                ds.club_name.get(s.from_club_id or "", s.from_club_id or ""),
                getattr(s, "_sold", False), _eur(s.sale_fee_eur),
                _eur(s.net_value_eur), len(s.season_evals),
                s.overall_rating, s.sporting_rating, s.sporting_raw_unadjusted,
                s.financial_rating, b.get("availability"), b.get("quality_z"),
                b.get("asset_return"), b.get("mv_trajectory"), b.get("purchase_eff"),
            ])

    # ---- loans.csv (standalone incoming loans track) ----
    if loans:
        with open(out_dir / "loans.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["league", "club", "season", "window", "player", "group",
                        "loan_fee", "mv_at_loan", "from_club", "injury_games_missed",
                        "loan_rating", "sporting", "loan_eff"])
            for ln in loans:
                w.writerow([
                    _lg(ln.league), ds.club_name.get(ln.club_id, ln.club_id),
                    f"{ln.season % 100:02d}/{(ln.season+1) % 100:02d}", ln.window,
                    ln.name, ln.group, _eur(ln.fee_eur), _eur(ln.mv_at_purchase),
                    ds.club_name.get(ln.from_club_id or "", ln.from_club_id or ""),
                    ln.injury_games_missed, ln.overall_rating, ln.sporting_rating,
                    ln.financial_rating,
                ])

    # ---- outbound_sales.csv (club selling execution & Bosman leakage) ----
    if outb.get("by_club"):
        with open(out_dir / "outbound_sales.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["league", "club", "n_sales", "sales_revenue_m", "sale_premium_pct",
                        "academy_sales_m", "n_bosman_leaks", "bosman_leakage_m",
                        "selling_score", "selling_score_shrunk", "selling_excess"])
            for r in outb["by_club"]:
                w.writerow([
                    _lg(r["league"]), r["club"], r["n_sales"], r["sales_revenue_m"],
                    r["sale_premium_pct"], r["academy_sales_m"], r["n_bosman_leaks"],
                    r["bosman_leakage_m"], r["selling_score"], r["selling_score_shrunk"],
                    r["selling_excess"],
                ])

    # ---- full JSON (compact windows.json saves ~14MB & speeds up app cold start 3x!) ----
    with open(out_dir / "windows.json", "w", encoding="utf-8") as f:
        json.dump(windows, f, ensure_ascii=False, separators=(",", ":"))
    with open(out_dir / "rollups.json", "w", encoding="utf-8") as f:
        json.dump(rollups, f, ensure_ascii=False, indent=1)
    loan_rows = []
    for ln in loans:
        b = getattr(ln, "_breakdown", {}) or {}
        loan_rows.append({
            "club_id": ln.club_id,
            "club": ds.club_name.get(ln.club_id, ln.club_id),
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
            "from_club": ds.club_name.get(ln.from_club_id or "", ln.from_club_id or ""),
            "injury_games_missed": ln.injury_games_missed,
            "rating": ln.overall_rating,
            "sporting": ln.sporting_rating,
            "loan_eff": ln.financial_rating,
            "sc_avail": b.get("availability"),
            "sc_quality_z": b.get("quality_z"),
        })
    from . import appdata

    with open(out_dir / "app_extras.json", "w", encoding="utf-8") as f:
        json.dump({
            "code_fingerprint": appdata.pipeline_code_fingerprint(),
            "loans": loan_rows,
            "sales": outb.get("sales", []),
            "bosman_leaks": outb.get("bosman_leaks", []),
        }, f, ensure_ascii=False, separators=(",", ":"))

    _write_markdown(ds, results, out_dir / "summary.md", validity=validity)


def _write_markdown(ds: Dataset, results: dict, path: Path,
                    validity: dict | None = None) -> None:
    windows = results["windows"]
    rollups = results["rollups"]
    outb = results.get("outbound") or {}
    loans = results.get("loans", [])
    rated = [w for w in windows if w["window_rating"] is not None]
    rated.sort(key=lambda w: -(w.get("window_rating_shrunk") or w["window_rating"] or 0))

    n_stitched = sum(1 for s in results["signings"] if s.stitched_loan)
    lines = ["# Transfer-window analysis 2019/20–2025/26 (Dual-Axis + Outbound + Loans)", ""]
    lines.append(f"- Windows analysed (with signings): **{len(rated)}**")
    lines.append(f"- Permanent signings scored: **{len(results['signings'])}** "
                 f"(incl. **{n_stitched}** loan-to-permanent stitched deals)")
    lines.append(f"- Standalone incoming loans scored: **{len(loans)}** "
                 f"(avg loan rating **{rollups.get('loans_summary', {}).get('overall_loan_rating')}/10**)")
    ob_sum = rollups.get("outbound_summary", {})
    lines.append(f"- Outbound market sales: **{ob_sum.get('n_sales', 0)}** "
                 f"(**€{ob_sum.get('total_sales_bn', 0)}B** total) · "
                 f"Prime Bosman leaks (age ≤ 29, MV ≥ €2m): **{ob_sum.get('n_bosman_leaks', 0)}** "
                 f"(**€{ob_sum.get('total_bosman_leakage_bn', 0)}B** forgone MV)")
    lines.append(f"- Overall weighted means: Composite **{rollups['overall_rating']}/10** · "
                 f"Sporting **{rollups.get('overall_sporting')}/10** · "
                 f"Financial **{rollups.get('overall_financial')}/10** "
                 f"(Mature ≤23/24 Composite: **{rollups.get('mature_overall_rating')}/10**)")
    lines.append(f"- Empirical-Bayes shrinkage k ≈ **{rollups.get('shrinkage_k')}** "
                 f"(Sporting k≈{rollups.get('shrinkage_k_sporting')}, "
                 f"Financial k≈{rollups.get('shrinkage_k_financial')}; Kish effective-N & season-block bootstrap).")
    if validity:
        reg = validity.get("regression") or {}
        oot = validity.get("oot") or {}
        oot_s = validity.get("oot_sporting") or {}
        oot_f = validity.get("oot_financial") or {}
        pl_pre = oot.get("placebo_pre") or {}
        concl = validity.get("conclusion") or (
            "These scores measure how well a club's signings played and held value once signed; "
            "they do not forecast extra league-table gains in future seasons beyond current form."
        )
        lines.append(
            f"- **In-sample validity** (`n={validity.get('n')}` club-seasons, full-spell score): "
            f"Spearman ρ(Composite, pos) = **{validity.get('corr_recruitment_vs_position')}**, "
            f"controlled Pooled OLS β = **{reg.get('pooled_beta')} (t={reg.get('pooled_t')})**, "
            f"Within-club FE β = **{reg.get('fe_beta')} (t={reg.get('fe_t')})**."
        )
        lines.append(
            f"- **Strict out-of-time validity** (zero future leakage — scored strictly using info ≤ season `y`): "
            f"vs pre-window `PPG_(y-1)` baseline: `t+1` PPG β = **{oot.get('pre_t1_ppg_beta')} (t={oot.get('pre_t1_ppg_t')}, "
            f"placebo p={pl_pre.get('perm_p_value')})**, `t+2` t = **{oot.get('pre_t2_ppg_t')}**, "
            f"`t+3` t = **{oot.get('pre_t3_ppg_t')}** · "
            f"incremental above same-season `PPG_y`: `t+1` PPG β = **{oot.get('inc_t1_ppg_beta')} (t={oot.get('inc_t1_ppg_t')})**, "
            f"`t+2` t = **{oot.get('inc_t2_ppg_t')}**, `t+3` t = **{oot.get('inc_t3_ppg_t')}**."
        )
        if oot_f.get("back_tm1_ppg_t") is not None:
            lines.append(
                f"- **Backwards pre-trend check** (predicting pre-arrival `PPG_(y-1)` from `≤ y` scores, "
                f"controlling for `PPG_(y-2)` + spend + league FE, `n={oot.get('back_tm1_ppg_n')}`): "
                f"Composite `t = {oot.get('back_tm1_ppg_t')}`, Sporting `t = {oot_s.get('back_tm1_ppg_t')}`, "
                f"Financial **`t = {oot_f.get('back_tm1_ppg_t'):+.2f}`** "
                "(the Financial score \"predicts\" the season before the signings arrived because clubs "
                "coming off a strong year get better entry terms and valuation tailwinds)."
            )
        lines.append(f"- **Takeaway:** {concl}")
    lines.append("")

    lines.append("## League averages (ex-ante weighted /10)")
    lines.append("| League | Signings | Composite | Sporting | Financial |")
    lines.append("|---|---:|---:|---:|---:|")
    for r in rollups["by_league"]:
        lines.append(f"| {_lg(r['league'])} | {r['n_signings']} | {r['rating']} "
                     f"| {r.get('sporting')} | {r.get('financial')} |")
    lines.append("")

    lines.append("## Top 20 clubs across Europe (≥15 signings, ranked by Within-League Excess ±vs League)")
    lines.append("| Club | League | N | ±vs Lg | Composite | Sporting | Financial | Selling | Total Win | Net Value |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    elig_clubs = [c for c in rollups["by_club"]
                  if c["n_signings"] >= 15 and c.get("rating_excess") is not None]
    elig_clubs.sort(key=lambda c: -c["rating_excess"])
    for c in elig_clubs[:20]:
        nv = f"€{c['net_value_m']:+.1f}m" if c.get("net_value_m") is not None else "—"
        sell = f"{c['selling_score_shrunk']}" if c.get("selling_score_shrunk") is not None else "—"
        tw = f"{c['total_window_score']}" if c.get("total_window_score") is not None else "—"
        lines.append(f"| {c['club']} | {_lg(c['league'])} | {c['n_signings']} "
                     f"| {c['rating_excess']:+.3f} | {c['rating_shrunk']} "
                     f"| {c.get('sporting_shrunk')} | {c.get('financial_shrunk')} "
                     f"| {sell} | {tw} | {nv} |")
    lines.append("")

    if outb.get("by_club"):
        lines.append("## Top 15 selling clubs (≥10 sales, Outbound Sales Execution & Retention)")
        lines.append("*Homegrown / Pre-19 Sales includes confirmed academy promotions plus players aged ≤ 23 with no paid arrival since 2019/20.*")
        lines.append("| Club | League | Sales | Revenue | Prem vs MV | Homegrown/Pre-19 | Bosman Leaks | Selling /10 |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
        sell_elig = [r for r in outb["by_club"]
                     if r["n_sales"] >= 10 and r.get("selling_score_shrunk") is not None]
        for r in sell_elig[:15]:
            prem = f"{r['sale_premium_pct']:+.1f}%" if r.get("sale_premium_pct") is not None else "—"
            lines.append(f"| {r['club']} | {_lg(r['league'])} | {r['n_sales']} "
                         f"| €{r['sales_revenue_m']:.1f}m | {prem} "
                         f"| €{r['academy_sales_m']:.1f}m | €{r['bosman_leakage_m']:.1f}m "
                         f"| {r['selling_score_shrunk']} |")
        lines.append("")

    MIN_N = 3
    sub_mature = [w for w in rated if w["n_signings"] >= MIN_N and w.get("is_mature", True)]
    sub_mature.sort(key=lambda w: -(
        (w.get("window_rating_shrunk") or w["window_rating"] or 0)
        - (w.get("league_prior") or 0)
    ))
    lines.append(f"## Best 20 mature windows (≤23/24, ≥{MIN_N} signings, ranked by ±vs League)")
    lines.append("| League | Club | Season | Window | Form. | N | Composite | Sporting | Financial | Strategy |")
    lines.append("|---|---|---|---|---|---:|---:|---:|---:|---:|")
    for w in sub_mature[:20]:
        lines.append(f"| {_lg(w['league'])} | {w['club']} | {w['season_label']} | {w['window']} "
                     f"| {w.get('formation') or '-'} | {w['n_signings']} | {w['window_rating']} "
                     f"| {w.get('sporting_rating')} | {w.get('financial_rating')} | {w.get('problem_resolution')} |")
    lines.append("")

    sub = [w for w in rated if w["n_signings"] >= MIN_N]
    sub.sort(key=lambda w: (
        (w.get("window_rating_shrunk") or w["window_rating"] or 0)
        - (w.get("league_prior") or 0)
    ))
    lines.append(f"## Worst 20 windows (≥{MIN_N} signings, ranked by ±vs League)")
    lines.append("| League | Club | Season | Window | Form. | N | Composite | Sporting | Financial | Unaddressed |")
    lines.append("|---|---|---|---|---|---:|---:|---:|---:|---|")
    for w in sub[:20]:
        lines.append(f"| {_lg(w['league'])} | {w['club']} | {w['season_label']} | {w['window']} "
                     f"| {w.get('formation') or '-'} | {w['n_signings']} | {w['window_rating']} "
                     f"| {w.get('sporting_rating')} | {w.get('financial_rating')} "
                     f"| {','.join(w['problems_unaddressed']) or '-'} |")
    lines.append("")

    sg = results["signings"]

    def table(title, items, note=""):
        lines.append(f"## {title}")
        if note:
            lines.append(f"*{note}*")
        lines.append("| Player | Club | Season | Fee | Sold | Sale | Cum.WAR | Composite | Sporting | Financial |")
        lines.append("|---|---|---|---:|:--:|---:|---:|---:|---:|---:|")
        for s in items:
            lines.append(f"| {s.name} | {ds.club_name.get(s.club_id, s.club_id)} "
                         f"| {s.season % 100:02d}/{(s.season+1) % 100:02d} "
                         f"| {_eur(s.fee_eur)} | {'Y' if getattr(s,'_sold',False) else 'N'} "
                         f"| {_eur(s.sale_fee_eur)} | {s.cumulative_impact:.2f} | {s.overall_rating} "
                         f"| {s.sporting_rating} | {s.financial_rating if s.financial_rating is not None else '-'} |")
        lines.append("")

    paid = [s for s in sg if s.fee_known and (s.fee_eur or 0) >= 25_000_000]
    sold = [s for s in sg if getattr(s, "_sold", False)
            and s.sale_fee_known and (s.sale_fee_eur or 0) > 0]
    multi_szn = [s for s in sg if len(s.season_evals) >= 2]

    table("Best 25 multi-season signings (≥2 seasons, Composite)", sorted(
        multi_szn, key=lambda s: (-(s.overall_rating or 0), -(s.cumulative_impact or 0)))[:25])
    table("Top 20 cumulative-impact cornerstones (WAR-seasons)", sorted(
        sg, key=lambda s: (-(s.cumulative_impact or 0), -(s.overall_rating or 0)))[:20],
        note="ranked by elite-starter season equivalents delivered at the club")
    table("Best 20 trades (bought, then sold)", sorted(
        sold, key=lambda s: (-(s.overall_rating or 0), -(s.sale_fee_eur or 0)))[:20],
        note="disclosed sale fee > €0, ranked by Dual-Axis Composite")
    table("Worst 20 big-money signings (fee ≥ €25m)", sorted(
        paid, key=lambda s: ((s.overall_rating or 0), -(s.fee_eur or 0)))[:20])

    if loans:
        lines.append("## Best 15 standalone incoming loans")
        lines.append("| Player | Club | Season | Window | Loan Fee | MV | Sporting | Loan Eff | Rating |")
        lines.append("|---|---|---|---|---:|---:|---:|---:|---:|")
        for ln in sorted(loans, key=lambda x: (-(x.overall_rating or 0), -(x.sporting_rating or 0)))[:15]:
            lines.append(f"| {ln.name} | {ds.club_name.get(ln.club_id, ln.club_id)} "
                         f"| {ln.season % 100:02d}/{(ln.season+1) % 100:02d} | {ln.window} "
                         f"| {_eur(ln.fee_eur)} | {_eur(ln.mv_at_purchase)} "
                         f"| {ln.sporting_rating} | {ln.financial_rating if ln.financial_rating is not None else '-'} "
                         f"| {ln.overall_rating} |")
        lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")
