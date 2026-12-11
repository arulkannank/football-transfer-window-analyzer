"""Tests for Tier 2 (Outbound Sales & Standalone Loans) and Tier 4 (Block Bootstrap & Excess Skill)."""
import numpy as np
import pandas as pd
import pytest
from conftest import player, rating_index

from ftw import analyze, baselines, outbound, stats
from ftw.dataset import Dataset


def test_outbound_sales_execution_academy_and_bosman_leaks():
    ds = Dataset(seasons=[2021, 2022])
    c = "100"
    ds.club_name[c] = "SellingFC"
    ds.club_league[(c, 2021)] = "GB1"
    ds.club_league[(c, 2022)] = "GB1"
    ds.transfers[(c, 2021, "summer")] = {
        "arrivals": [
            # Internal academy promotion
            {"pid": "a1", "name": "Academy Kid", "position": "Midfielder", "group": "MID",
             "age": 19, "fee": {"eur": 0, "known": True, "loan": False, "free": True},
             "mv_at": 2_000_000, "counterpart_club_id": "999", "counterpart_club_name": "SellingFC U21",
             "season": 2021, "league": "GB1"},
        ],
        "departures": [
            # Sold academy kid for 2x MV -> high execution score + academy revenue
            {"pid": "a1", "name": "Academy Kid", "position": "Midfielder", "group": "MID",
             "age": 20, "fee": {"eur": 40_000_000, "known": True, "loan": False, "free": False},
             "mv_at": 20_000_000, "counterpart_club_id": "200", "counterpart_club_name": "BigFC",
             "season": 2021, "league": "GB1"},
            # Prime-age star (age 25, MV €50m) leaves on Bosman free -> asset leakage!
            {"pid": "b1", "name": "Prime Star", "position": "Centre-Forward", "group": "CF",
             "age": 25, "fee": {"eur": 0, "known": True, "loan": False, "free": True},
             "mv_at": 50_000_000, "counterpart_club_id": "300", "counterpart_club_name": "RivalFC",
             "season": 2021, "league": "GB1"},
            # 33yo veteran leaves on free -> normal wind-down, NOT prime Bosman leak
            {"pid": "v1", "name": "Old Vet", "position": "Centre-Back", "group": "CB",
             "age": 33, "fee": {"eur": 0, "known": True, "loan": False, "free": True},
             "mv_at": 4_000_000, "counterpart_club_id": "400", "counterpart_club_name": "OtherFC",
             "season": 2021, "league": "GB1"},
        ],
    }
    bl = baselines.Baselines(league_median_fee={"GB1": 15_000_000.0})
    ob = outbound.analyze_outbound(ds, bl)
    assert len(ob["sales"]) == 1
    assert ob["sales"][0]["is_academy"] is True
    assert ob["sales"][0]["sale_score"] >= 8.5
    assert len(ob["bosman_leaks"]) == 1                # excludes 33yo veteran!
    assert ob["bosman_leaks"][0]["name"] == "Prime Star"
    crow = ob["by_club_map"][c]
    assert crow["sales_revenue_m"] == 40.0
    assert crow["academy_sales_m"] == 40.0
    assert crow["sale_premium_pct"] == 100.0
    assert crow["bosman_leakage_m"] == 50.0


def test_outbound_espanyol_to_barcelona_sale_not_dropped_as_internal():
    # Regression for Issue #3: Joan García €25m Espanyol -> Barcelona must NOT be dropped!
    ds = Dataset(seasons=[2025])
    ds.club_name["714"] = "RCD Espanyol Barcelona"
    ds.club_league[("714", 2025)] = "ES1"
    ds.transfers[("714", 2025, "summer")] = {
        "arrivals": [],
        "departures": [
            {"pid": "561613", "name": "Joan García", "position": "Goalkeeper", "group": "GK",
             "age": 24, "fee": {"eur": 25_000_000, "known": True, "loan": False, "free": False},
             "mv_at": 25_000_000, "counterpart_club_id": "131", "counterpart_club_name": "Barcelona",
             "season": 2025, "league": "ES1"},
        ],
    }
    bl = baselines.Baselines(league_median_fee={"ES1": 4_000_000.0})
    ob = outbound.analyze_outbound(ds, bl)
    assert len(ob["sales"]) == 1
    assert ob["sales"][0]["name"] == "Joan García"
    assert ob["by_club_map"]["714"]["sales_revenue_m"] == 25.0


def test_fast_app_bundle_parity_and_hit_rate_pct(tmp_path):
    # Verify report.write_all + appdata.load_app_bundle('precomputed') matches live DataFrames,
    # populates mature_*_excess, window_excess, age, and scales hit_rate_pct to 0..100 (not 0..1).
    import json
    from ftw import appdata, report, validity

    ds = Dataset(seasons=[2020, 2021, 2022, 2023])
    c = "100"
    ds.club_name[c] = "FastFC"
    for s in range(2019, 2024):
        ds.club_league[(c, s)] = "GB1"
        ds.matches[(c, s)] = 38
        ds.standings[(c, s)] = {"position": 6, "played": 38, "points": 62}
        ds.rosters[(c, s)] = [
            player("p1", "Perm Star", "Centre-Forward", 3000, c, s),
            player("l1", "Loan Hero", "Left Winger", 2800, c, s),
        ]
        ds.squad_mv[(c, s)] = {"p1": 30_000_000, "l1": 20_000_000}
        ds.ratings_index[("GB1", s)] = rating_index(
            [("Perm Star", "FastFC", 7.2), ("Loan Hero", "FastFC", 7.1)])
    ds.rosters[(c, 2019)] = []
    ds.transfers[(c, 2020, "summer")] = {
        "arrivals": [
            {"pid": "p1", "name": "Perm Star", "position": "Centre-Forward", "group": "CF",
             "age": 22, "fee": {"eur": 20_000_000, "known": True, "loan": False, "free": False},
             "mv_at": 20_000_000, "counterpart_club_id": "200", "season": 2020, "league": "GB1"},
            {"pid": "l1", "name": "Loan Hero", "position": "Left Winger", "group": "LW",
             "age": 21, "fee": {"eur": 0, "known": True, "loan": True, "free": False},
             "mv_at": 20_000_000, "counterpart_club_id": "300", "season": 2020, "league": "GB1"},
        ],
        "departures": [],
    }
    res = analyze.analyze(ds, log=lambda *a, **k: None, bootstrap=False)
    val = validity.run(ds, res, log=lambda *a, **k: None)
    out_dir = tmp_path / "out"
    report.write_all(ds, res, out_dir=out_dir, validity=val)
    with open(out_dir / "validity.json", "w", encoding="utf-8") as f:
        json.dump(val, f)

    bundle = appdata.load_app_bundle(out_dir=out_dir, dataset_path=tmp_path / "missing.pkl")
    assert bundle is not None
    _r, sdf, ldf, _odf, _bdf, wdf, clubs, _v, mode = bundle
    assert mode == "precomputed"
    assert len(sdf) == 1 and int(sdf.iloc[0]["age"]) == 22
    assert len(ldf) == 1 and ldf.iloc[0]["club"] == "FastFC"
    assert "window_excess" in wdf.columns and pd.notna(wdf.loc[wdf["n_signings"] > 0, "window_excess"]).all()
    assert clubs.iloc[0]["hit_rate_pct"] == pytest.approx(100.0)
    assert clubs.iloc[0]["mature_sporting_excess"] is not None
    assert clubs.iloc[0]["mature_financial_excess"] is not None
    # The takeaway survives the precomputed round-trip and matches its own numbers
    # (this one-club fixture is too small for the out-of-time regressions to run).
    assert _v.get("conclusion") == validity.interpret(_v)["conclusion"]
    assert _v["conclusion"].startswith("Not enough")

    # If pipeline code changes without rerunning `run.py analyze`, precomputed JSONs
    # MUST be invalidated so the app falls back to live re-scoring instead of stale numbers.
    import pickle
    ds_file = tmp_path / "ds.pkl"
    with open(ds_file, "wb") as f:
        pickle.dump(ds, f)
    # Re-write outputs AFTER ds_file so mtime passes, isolating the code-fingerprint check
    report.write_all(ds, res, out_dir=out_dir, validity=val)
    with open(out_dir / "validity.json", "w", encoding="utf-8") as f:
        json.dump(val, f)
    assert appdata.load_app_bundle(out_dir=out_dir, dataset_path=ds_file)[-1] == "precomputed"
    stale_bundle = appdata.load_app_bundle(
        out_dir=out_dir, dataset_path=ds_file, expected_fingerprint="changed_code_sha"
    )
    assert stale_bundle is not None and stale_bundle[-1] == "live"


def test_season_block_bootstrap_returns_excess_rank_ci():
    arrays = {
        "A": np.array([7.0, 7.2, 6.8, 7.5, 6.9, 7.1, 7.3, 6.7, 7.4, 7.0]),
        "B": np.array([4.0, 4.2, 3.8, 4.5, 3.9, 4.1, 4.3, 3.7, 4.4, 4.0]),
    }
    weights = {k: np.ones(10) for k in arrays}
    seasons = {k: np.array([2019, 2019, 2020, 2020, 2021, 2021, 2022, 2022, 2023, 2023]) for k in arrays}
    priors = {"A": 5.0, "B": 5.0}
    leagues = {"A": "GB1", "B": "GB1"}
    ci = stats.bootstrap_club_intervals(
        arrays, weights, priors, k=10.0, eligible={"A", "B"},
        B=100, seed=0, club_league=leagues, club_seasons=seasons,
    )
    assert ci["A"]["excess_rank_lo"] == 1 and ci["A"]["excess_rank_hi"] == 1
    assert ci["B"]["excess_rank_lo"] == 2 and ci["B"]["excess_rank_hi"] == 2
    assert ci["A"]["lo"] < ci["A"]["hi"]


def test_standalone_loans_and_excess_skill_in_analyze():
    ds = Dataset(seasons=[2020, 2021, 2022, 2023])
    c = "100"
    ds.club_name[c] = "LoanFC"
    for s in range(2019, 2024):
        ds.club_league[(c, s)] = "GB1"
        ds.matches[(c, s)] = 38
        ds.rosters[(c, s)] = [
            player("p1", "Perm Star", "Centre-Forward", 3000, c, s),
            player("l1", "Loan Hero", "Left Winger", 2800, c, s),
        ]
        ds.squad_mv[(c, s)] = {"p1": 30_000_000, "l1": 20_000_000}
        ds.ratings_index[("GB1", s)] = rating_index(
            [("Perm Star", "LoanFC", 7.2), ("Loan Hero", "LoanFC", 7.1)])
    ds.rosters[(c, 2019)] = []  # neither was at club in 2019
    ds.transfers[(c, 2020, "summer")] = {
        "arrivals": [
            {"pid": "p1", "name": "Perm Star", "position": "Centre-Forward", "group": "CF",
             "age": 24, "fee": {"eur": 20_000_000, "known": True, "loan": False, "free": False},
             "mv_at": 20_000_000, "counterpart_club_id": "200", "season": 2020, "league": "GB1"},
            {"pid": "l1", "name": "Loan Hero", "position": "Left Winger", "group": "LW",
             "age": 23, "fee": {"eur": 0, "known": True, "loan": True, "free": False},
             "mv_at": 20_000_000, "counterpart_club_id": "300", "season": 2020, "league": "GB1"},
        ],
        "departures": [],
    }
    res = analyze.analyze(ds, log=lambda *a, **k: None, bootstrap=False)
    assert [s.pid for s in res["signings"]] == ["p1"]
    assert [ln.pid for ln in res["loans"]] == ["l1"]
    assert res["loans"][0].overall_rating > 7.5
    club_row = res["rollups"]["by_club"][0]
    assert club_row["rating_excess"] is not None
    assert club_row["n_loans"] == 1
    assert club_row["mature_n"] == 1
