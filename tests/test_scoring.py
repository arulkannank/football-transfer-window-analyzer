import pytest

from ftw import baselines, scoring


# ---- component helpers ----
def test_avail_frac_monotonic():
    assert scoring._avail_frac(0.0) == pytest.approx(0.0)
    assert scoring._avail_frac(0.425) == pytest.approx(0.5)
    assert scoring._avail_frac(0.85) == pytest.approx(1.0)
    assert scoring._avail_frac(1.0) == pytest.approx(1.0)


def test_quality_frac_z_score():
    assert scoring._quality_frac(-2.0) == pytest.approx(0.0)
    assert scoring._quality_frac(1.5) == pytest.approx(1.0)
    assert 0.5 < scoring._quality_frac(0.0) < 0.65
    assert scoring._quality_frac(None) is None


def test_season_sporting_strictly_monotonic():
    # More minutes at equal quality ALWAYS increases Sporting Impact
    s_low = scoring._season_sporting(0.40, 0.60)
    s_mid = scoring._season_sporting(0.60, 0.60)
    s_hi = scoring._season_sporting(0.95, 0.60)
    assert 0.0 < s_low < s_mid < s_hi <= 10.0
    # Higher quality at equal minutes ALWAYS increases Sporting Impact
    assert scoring._season_sporting(0.80, 0.30) < scoring._season_sporting(0.80, 0.80)
    # Zero minutes -> 0.0
    assert scoring._season_sporting(0.0, 1.0) == 0.0


def test_purchase_eff_unit():
    assert scoring._purchase_eff_unit(60, True, False, 100) == pytest.approx(1.0)   # 40% discount
    assert scoring._purchase_eff_unit(100, True, False, 100) == pytest.approx(0.5)  # paid MV
    assert scoring._purchase_eff_unit(140, True, False, 100) == pytest.approx(0.0)  # 40% overpay
    assert scoring._purchase_eff_unit(0, True, True, 100) == pytest.approx(scoring.FREE_EFF_SCORE)
    assert scoring._purchase_eff_unit(50, False, False, 100) is None                # unknown fee


def test_log_ratio_unit_symmetric():
    assert scoring._log_ratio_unit(100, 100) == pytest.approx(0.5)
    up = scoring._log_ratio_unit(200, 100)
    dn = scoring._log_ratio_unit(50, 100)
    assert up + dn == pytest.approx(1.0)
    assert scoring._log_ratio_unit(0, 100) == 0.0


# ---- full Dual-Axis scoring ----
def _sale(ds, club, season, window, fee, mv):
    ds.departures_by_pid["9"] = [{
        "club_id": club, "season": season, "window": window, "fee_eur": fee,
        "fee_known": True, "is_loan": False, "mv": mv, "group": "CF", "to_club_id": "200"}]


def test_sold_player_dual_axis_and_spell_bound(base_ds, make_signing):
    _sale(base_ds, "100", 2021, "summer", 150_000_000, 120_000_000)
    sg = make_signing(season=2019, fee=50_000_000, mv=50_000_000)
    scoring.score_signing(base_ds, sg, 2023)
    assert sg._sold is True
    assert [e["season"] for e in sg.season_evals] == [2019, 2020]   # summer sale excludes 2021
    assert sg.sporting_rating > 8.0                                 # ~94% mins, +0.5 rating
    assert sg.financial_rating > 8.0                                # 3x resale profit
    assert sg.net_value_eur == 100_000_000
    assert 0.0 <= sg.overall_rating <= 10.0


def test_winter_sale_keeps_partial_season(base_ds, make_signing):
    _sale(base_ds, "100", 2021, "winter", 150_000_000, 120_000_000)
    sg = make_signing(season=2019, fee=50_000_000, mv=50_000_000)
    scoring.score_signing(base_ds, sg, 2023)
    assert [e["season"] for e in sg.season_evals] == [2019, 2020, 2021]


def test_pure_financial_has_zero_minutes_coupling(base_ds, make_signing):
    # Changing minutes must NOT alter financial_rating (strict axis orthogonality)
    sg1 = make_signing(season=2019, fee=40_000_000, mv=40_000_000)
    scoring.score_signing(base_ds, sg1, 2021)
    fin_high_min = sg1.financial_rating
    sport_high_min = sg1.sporting_rating

    for s in (2019, 2020, 2021):
        base_ds.rosters[("100", s)][0].minutes = 500
    sg2 = make_signing(season=2019, fee=40_000_000, mv=40_000_000)
    scoring.score_signing(base_ds, sg2, 2021)
    assert sg2.financial_rating == pytest.approx(fin_high_min)
    assert sg2.sporting_rating < sport_high_min


def test_age_curve_protects_veteran_depreciation(base_ds, make_signing):
    # Age 31 player whose MV drops 30%/yr matches age expectation (~0.50 financial, not 0)
    bl = baselines.Baselines(age_mv_curve={a: (0.70 if a >= 31 else 1.0) for a in range(18, 35)})
    base_ds.squad_mv[("100", 2019)] = {"9": 35_000_000}
    base_ds.squad_mv[("100", 2020)] = {"9": 24_500_000}
    sg = make_signing(season=2019, fee=50_000_000, mv=50_000_000, age=31)
    scoring.score_signing(base_ds, sg, 2020, baselines=bl)
    # 50m * 0.7^2 = 24.5m -> exactly matches age-expected trajectory -> ~5.0 financial!
    assert 4.8 <= sg.financial_rating <= 5.2


def test_ex_ante_weight_independent_of_outcomes(base_ds, make_signing):
    bl = baselines.Baselines(league_median_fee={"GB1": 10_000_000.0})
    sg_hi = make_signing(season=2019, fee=40_000_000, mv=40_000_000)
    scoring.score_signing(base_ds, sg_hi, 2021, baselines=bl)
    w_before = sg_hi.weight
    # Drop minutes to 0 -> ex-ante weight MUST stay identical
    for s in (2019, 2020, 2021):
        base_ds.rosters[("100", s)][0].minutes = 0
    sg_lo = make_signing(season=2019, fee=40_000_000, mv=40_000_000)
    scoring.score_signing(base_ds, sg_lo, 2021, baselines=bl)
    assert sg_lo.weight == pytest.approx(w_before) == pytest.approx(2.0)


def test_winter_denominator(make_signing):
    from conftest import player, rating_index
    from ftw.dataset import Dataset
    ds = Dataset(seasons=[2019, 2020])
    c = "100"
    ds.club_name[c] = "X"
    for s, mins in [(2019, 1500), (2020, 3000)]:
        ds.club_league[(c, s)] = "GB1"
        ds.matches[(c, s)] = 38
        ds.rosters[(c, s)] = [player("9", "P", "Centre-Forward", mins, c, s)]
        ds.squad_mv[(c, s)] = {"9": 40_000_000}
        ds.pos_rating_avg[("GB1", s, "CF")] = 6.8
        ds.ratings_index[("GB1", s)] = rating_index([("P", "X", 7.0)])
    sg = make_signing(pid="9", name="P", club="100", season=2019, window="winter",
                      fee=40_000_000, mv=40_000_000)
    scoring.score_signing(ds, sg, 2020)
    e19 = next(e for e in sg.season_evals if e["season"] == 2019)
    assert e19["minutes_share"] == pytest.approx(0.877, abs=0.01)


def test_bought_before_no_fabricated_cost_basis(make_signing):
    from conftest import player, rating_index
    from ftw.dataset import Dataset
    ds = Dataset(seasons=[2020, 2021])
    c = "100"
    ds.club_name[c] = "X"
    for s, mins in [(2019, 2000), (2020, 3000), (2021, 3000)]:
        ds.club_league[(c, s)] = "GB1"
        ds.matches[(c, s)] = 38
        ds.rosters[(c, s)] = [player("9", "P", "Centre-Forward", mins, c, s)]
        ds.squad_mv[(c, s)] = {"9": 500_000}
        ds.pos_rating_avg[("GB1", s, "CF")] = 6.8
        ds.ratings_index[("GB1", s)] = rating_index([("P", "X", 7.0)])
    ds.departures_by_pid["9"] = [{"club_id": c, "season": 2022, "window": "summer",
                                  "fee_eur": 15_000_000, "fee_known": True, "is_loan": False,
                                  "mv": 12_000_000, "group": "CF", "to_club_id": "200"}]
    sg = make_signing(pid="9", name="P", club="100", season=2020, window="summer",
                      fee=None, mv=500_000)
    sg.fee_known = False
    scoring.score_signing(ds, sg, 2021)
    assert sg._sold is True
    assert sg._breakdown.get("asset_return") is None


def test_winter_signing_ignores_prior_summer_departure(base_ds, make_signing):
    _sale(base_ds, "100", 2020, "summer", 0, 5_000_000)
    sg = make_signing(season=2020, window="winter", fee=5_000_000, mv=5_000_000)
    scoring.score_signing(base_ds, sg, 2021)
    assert sg._sold is False
    assert [e["season"] for e in sg.season_evals] == [2020, 2021]


def test_without_club_bounds_spell_without_marking_sold(base_ds, make_signing):
    base_ds.departures_by_pid["9"] = [{
        "club_id": "100", "season": 2020, "window": "summer", "fee_eur": None,
        "fee_known": False, "is_loan": False, "mv": 10_000_000, "group": "CF", "to_club_id": "515"}]
    sg = make_signing(season=2019, fee=20_000_000, mv=20_000_000)
    scoring.score_signing(base_ds, sg, 2021)
    assert sg._sold is False
    assert [e["season"] for e in sg.season_evals] == [2019]


def test_free_signing_tiny_sale_uses_fee_floor(base_ds, make_signing):
    # Free signing sold for €50k should NOT look like a 10x blockbuster (cost floored at €1.5m)
    _sale(base_ds, "100", 2020, "summer", 50_000, 500_000)
    sg = make_signing(season=2019, fee=0, mv=1_000_000, is_free=True, fee_known=True)
    scoring.score_signing(base_ds, sg, 2021)
    assert sg._breakdown["asset_return"] < 3.0


def test_phase_b_allcomp_minutes_credit(base_ds, make_signing):
    # Player rested in league (2000/3420 = 58%) but plays heavy UCL/cup minutes (3900/5040 = 77%)
    for s in (2019, 2020, 2021):
        base_ds.rosters[("100", s)][0].minutes = 2000
    sg_lg = make_signing(season=2019, fee=50_000_000, mv=50_000_000)
    scoring.score_signing(base_ds, sg_lg, 2021)

    for s in (2019, 2020, 2021):
        base_ds.allcomp_minutes[("100", s)] = {"9": 3900}
        base_ds.allcomp_matches[("100", s)] = 56
    sg_ac = make_signing(season=2019, fee=50_000_000, mv=50_000_000)
    scoring.score_signing(base_ds, sg_ac, 2021)
    assert sg_ac.used_allcomp is True
    assert sg_ac.sporting_rating > sg_lg.sporting_rating + 1.0


def test_phase_b_exact_winter_date_prorating(base_ds, make_signing):
    # Jan 31 deadline arrival (~39% of season left, not fixed 50%)
    base_ds.rosters[("100", 2019)][0].minutes = 1100
    base_ds.transfer_dates[("9", "100", 2019, "in")] = "2020-01-31"
    sg = make_signing(season=2019, window="winter", fee=30_000_000, mv=30_000_000)
    scoring.score_signing(base_ds, sg, 2019)
    e19 = sg.season_evals[0]
    assert 0.35 <= e19["date_fraction"] <= 0.42
    assert e19["minutes_share"] > 0.75


def test_phase_b_injury_helps_rodri_but_blocks_chronic_flop(base_ds, make_signing):
    # Case 1 (Rodri-like): 2 healthy full seasons + 1 freak ACL season (35 games missed, 90 mins)
    base_ds.rosters[("100", 2021)][0].minutes = 90
    base_ds.injuries[("9", 2021)] = {"games_missed": 35, "days": 220, "major": True}
    sg_rodri = make_signing(season=2019, fee=70_000_000, mv=70_000_000)
    scoring.score_signing(base_ds, sg_rodri, 2021)
    assert sg_rodri.injury_games_missed == 35
    assert sg_rodri.sporting_rating > sg_rodri.sporting_raw_unadjusted + 1.0

    # Case 2 (Chronically injured flop): misses 36 games & plays 90 mins in EVERY season
    for s in (2019, 2020, 2021):
        base_ds.rosters[("100", s)][0].minutes = 90
        base_ds.injuries[("9", s)] = {"games_missed": 36, "days": 250, "major": True}
    sg_flop = make_signing(season=2019, fee=60_000_000, mv=60_000_000)
    scoring.score_signing(base_ds, sg_flop, 2021)
    # Must NEVER inflate a 90-min-per-year chronic injury flop into a high score!
    assert sg_flop.sporting_rating < 2.0


def test_bosman_amortization_distinguishes_5yr_servant_from_1yr_flop(make_signing):
    from conftest import player, rating_index
    from ftw.dataset import Dataset
    ds = Dataset(seasons=[2019, 2020, 2021, 2022, 2023, 2024])
    c = "100"
    ds.club_name[c] = "Lille"
    for s in range(2019, 2025):
        ds.club_league[(c, s)] = "FR1"
        ds.matches[(c, s)] = 38
        ds.rosters[(c, s)] = [player("9", "Star", "Centre-Forward", 3000, c, s, league="FR1")]
        ds.squad_mv[(c, s)] = {"9": 35_000_000}
        ds.pos_rating_avg[("FR1", s, "CF")] = 6.8
        ds.ratings_index[("FR1", s)] = rating_index([("Star", "Lille", 7.2)])

    # Case A: 5-year servant leaving on Bosman free (sale_fee=0 after 5 full years)
    ds.departures_by_pid["9"] = [{
        "club_id": c, "season": 2024, "window": "summer", "fee_eur": 0,
        "fee_known": True, "is_loan": False, "mv": 35_000_000, "group": "CF", "to_club_id": "200"}]
    sg5 = make_signing(pid="9", name="Star", club=c, season=2019, fee=30_000_000, mv=30_000_000)
    scoring.score_signing(ds, sg5, 2024)

    # Case B: 1-year flop whose MV collapsed and left on free after 1 season
    ds.squad_mv[(c, 2019)] = {"9": 4_000_000}
    ds.departures_by_pid["9"] = [{
        "club_id": c, "season": 2020, "window": "summer", "fee_eur": 0,
        "fee_known": True, "is_loan": False, "mv": 4_000_000, "group": "CF", "to_club_id": "200"}]
    sg1 = make_signing(pid="9", name="Star", club=c, season=2019, fee=30_000_000, mv=30_000_000)
    scoring.score_signing(ds, sg1, 2024)

    # 5-yr servant gets amortised credit (~4-5/10, still below a cash profit), while 1-yr flop stays crushed
    assert 3.5 <= sg5.financial_rating <= 6.5
    assert sg1.financial_rating < 2.0


def test_league_relative_fee_floor_scales_with_league_median():
    bl = baselines.Baselines(league_median_fee={"NL1": 1_000_000.0, "GB1": 16_000_000.0})
    assert bl.fee_floor("NL1") == pytest.approx(350_000.0)
    assert bl.fee_floor("GB1") == pytest.approx(3_000_000.0)


def test_same_window_buy_and_flip_captures_sale(base_ds, make_signing):
    # Bought in summer 2020 for €10m, flipped same summer to club "300" for €25m
    base_ds.departures_by_pid["9"] = [{
        "club_id": "100", "season": 2020, "window": "summer", "fee_eur": 25_000_000,
        "fee_known": True, "is_loan": False, "mv": 20_000_000, "group": "CF", "to_club_id": "300"}]
    sg = make_signing(season=2020, window="summer", fee=10_000_000, mv=10_000_000)
    sg.from_club_id = "200"
    scoring.score_signing(base_ds, sg, 2021)
    assert sg._sold is True
    assert sg.sale_fee_eur == 25_000_000
    assert sg.net_value_eur == 15_000_000
    assert sg.financial_rating > 7.5


def test_date_bounded_winter_injury_blocks_previous_club_injury(base_ds, make_signing):
    # Player injured at PREVIOUS club in Sep-Nov 2019 (18 games), transfers Jan 20 2020, healthy rest of season
    base_ds.rosters[("100", 2019)][0].minutes = 600
    base_ds.transfer_dates[("9", "100", 2019, "in")] = "2020-01-20"
    base_ds.injuries[("9", 2019)] = {
        "games_missed": 18, "days": 75, "major": True,
        "events": [{"from": "2019-09-01", "until": "2019-11-15", "days": 75, "games_missed": 18}],
    }
    sg = make_signing(season=2019, window="winter", fee=30_000_000, mv=30_000_000)
    scoring.score_signing(base_ds, sg, 2019)
    assert sg.injury_games_missed == 0   # Autumn injury at prior club must NOT be credited to new club!


def test_unknown_fee_no_double_count_and_downweighted(base_ds, make_signing):
    base_ds.squad_mv[("100", 2021)] = {"9": 100_000_000}
    sg = make_signing(season=2019, fee=None, mv=10_000_000, fee_known=False)
    scoring.score_signing(base_ds, sg, 2021)
    assert sg.financial_confidence == "low"
    assert sg._breakdown["asset_return"] is None      # never fabricated from MV!
    assert sg.financial_rating < 9.0                  # mildly shrunk toward 5.0 (cannot hit fake 10.0)


def test_minutes_shrinkage_tames_cameo_rating_z():
    z_cameo = scoring._shrink_z(10.0, 90)
    z_starter = scoring._shrink_z(2.0, 3000)
    assert z_cameo < 2.0                              # 90-min outlier z=+10 shrunk heavily
    assert z_starter > 1.7                            # 3000-min starter barely shrunk


def test_prime_flop_loan_out_penalised_but_youth_loan_protected(base_ds, make_signing):
    # Remove player from 2020 roster while club stays in top-flight (loaned out in 2020)
    base_ds.rosters[("100", 2020)] = []
    sg_prime = make_signing(season=2019, fee=35_000_000, mv=35_000_000, age=26)
    sg_youth = make_signing(season=2019, fee=35_000_000, mv=35_000_000, age=19)
    scoring.score_signing(base_ds, sg_prime, 2021)
    scoring.score_signing(base_ds, sg_youth, 2021)
    assert sg_prime.loan_out_seasons == 1
    assert sg_youth.loan_out_seasons == 1
    assert sg_prime.sporting_rating < sg_youth.sporting_rating - 1.0


def test_standalone_loan_scoring(base_ds, make_signing):
    sg_free_loan = make_signing(season=2019, fee=0, mv=20_000_000, is_loan=True, fee_known=True)
    sg_costly_loan = make_signing(season=2019, fee=8_000_000, mv=20_000_000, is_loan=True, fee_known=True)
    scoring.score_loan(base_ds, sg_free_loan, 2021)
    scoring.score_loan(base_ds, sg_costly_loan, 2021)
    assert sg_free_loan.spell_status == "loan"
    assert sg_free_loan.financial_rating == pytest.approx(9.0)
    assert sg_costly_loan.financial_rating < 2.0
    assert sg_free_loan.overall_rating > sg_costly_loan.overall_rating


def test_released_free_signing_has_zero_realized_value_no_fake_profit(base_ds, make_signing):
    # Regression for Issue #2 (Rabiot/Lingard/Santi Mina): free signing later released to
    # Without Club (515) must have realized end_val = 0 -> net_value_eur = 0, NEVER +mv_last!
    base_ds.squad_mv[("100", 2019)] = {"9": 35_000_000}
    base_ds.departures_by_pid["9"] = [{
        "club_id": "100", "season": 2020, "window": "summer", "fee_eur": None,
        "fee_known": False, "is_loan": False, "mv": 35_000_000, "group": "CF", "to_club_id": "515"}]
    sg = make_signing(season=2019, fee=0, mv=30_000_000, is_free=True, fee_known=True)
    scoring.score_signing(base_ds, sg, 2021)
    assert sg.spell_status == "released"
    assert sg.net_value_eur == 0


def test_zero_injury_sporting_matches_unadjusted_exactly(base_ds, make_signing):
    # Even with a prime-age flop-loan season AND sub-season shrinkage, a player with
    # 0 injury games must have sporting_rating == sporting_raw_unadjusted (pure injury diff).
    base_ds.rosters[("100", 2020)] = []   # 1 flop-loan season
    sg = make_signing(season=2019, fee=35_000_000, mv=35_000_000, age=26)
    scoring.score_signing(base_ds, sg, 2021)
    assert sg.injury_games_missed == 0
    assert sg.sporting_rating == pytest.approx(sg.sporting_raw_unadjusted)

    # Also check winter sub-season with 0 injuries
    sg_w = make_signing(season=2019, window="winter", fee=20_000_000, mv=20_000_000)
    scoring.score_signing(base_ds, sg_w, 2019)
    assert sg_w.injury_games_missed == 0
    assert sg_w.sporting_rating == pytest.approx(sg_w.sporting_raw_unadjusted)


def test_as_of_season_truncates_future_seasons_and_sales(base_ds, make_signing):
    # Regression for Issue #1: as_of_season=2019 must ignore 2020/2021 ratings, MVs, and sales!
    _sale(base_ds, "100", 2021, "summer", 150_000_000, 120_000_000)
    base_ds.squad_mv[("100", 2019)] = {"9": 50_000_000}
    base_ds.squad_mv[("100", 2020)] = {"9": 120_000_000}
    sg = make_signing(season=2019, fee=50_000_000, mv=50_000_000)
    scoring.score_signing(base_ds, sg, 2023, as_of_season=2019)
    assert [e["season"] for e in sg.season_evals] == [2019]
    assert sg._sold is False
    assert sg.sale_fee_eur is None
    assert sg.net_value_eur == 0
