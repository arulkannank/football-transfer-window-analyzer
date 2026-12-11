import pytest
from conftest import player, rating_index

from ftw import analyze
from ftw.dataset import Dataset


def test_is_internal_promotion():
    # True internal reserve / youth teams
    assert analyze.is_internal_promotion("Real Madrid Castilla", "Real Madrid")
    assert analyze.is_internal_promotion("Atlético Madrid B", "Atlético de Madrid")
    assert analyze.is_internal_promotion("Atl. Madrileño", "Atlético de Madrid")
    assert analyze.is_internal_promotion("Sevilla Atlético", "Sevilla FC")
    assert analyze.is_internal_promotion("Depor Fabril", "Deportivo de La Coruña")
    assert analyze.is_internal_promotion("FC Barcelona Atlètic", "FC Barcelona")
    assert analyze.is_internal_promotion("Man City U21", "Manchester City")
    assert analyze.is_internal_promotion("Man Utd U21", "Manchester United")
    assert analyze.is_internal_promotion("Valencia Mestalla", "Valencia CF")
    assert analyze.is_internal_promotion("RC Celta Fortuna", "Celta de Vigo")
    assert analyze.is_internal_promotion("Betis Deportivo", "Real Betis Balompié")
    assert analyze.is_internal_promotion("Juventus Next Gen", "Juventus FC")
    assert analyze.is_internal_promotion("Fiorentina Primavera", "ACF Fiorentina")
    assert analyze.is_internal_promotion("Racing Strasbourg B", "RC Strasbourg Alsace")
    assert analyze.is_internal_promotion("Brest B", "Stade Brestois 29")
    assert analyze.is_internal_promotion("Milan Futuro", "AC Milan")
    assert analyze.is_internal_promotion("Paris SG U19", "Paris Saint-Germain")
    assert analyze.is_internal_promotion("Olymp. Lyon B", "Olympique Lyon")
    assert analyze.is_internal_promotion("B. Dortmund II", "Borussia Dortmund")
    assert analyze.is_internal_promotion("Fortuna U19", "Fortuna Sittard")
    # Distinct senior & rival reserve clubs that MUST NOT collide
    assert not analyze.is_internal_promotion("Real Madrid Castilla", "Atlético de Madrid")
    assert not analyze.is_internal_promotion("Atlético Madrid B", "Real Madrid")
    assert not analyze.is_internal_promotion("Atl. Madrileño", "Real Madrid")
    assert not analyze.is_internal_promotion("Milan Futuro", "Inter Milan")
    assert not analyze.is_internal_promotion("Man Utd U21", "Manchester City")
    assert not analyze.is_internal_promotion("Man City U21", "Manchester United")
    assert not analyze.is_internal_promotion("Paris FC B", "Paris Saint-Germain")
    assert not analyze.is_internal_promotion("Paris SG U19", "Paris FC")
    assert not analyze.is_internal_promotion("Depor Fabril", "Deportivo Alavés")
    assert not analyze.is_internal_promotion("Villarreal CF B", "Aston Villa")
    assert not analyze.is_internal_promotion("FC Bayern II", "Bayer 04 Leverkusen")
    assert not analyze.is_internal_promotion("FC Barcelona Atlètic", "RCD Espanyol Barcelona")
    assert not analyze.is_internal_promotion("Barcelona", "RCD Espanyol Barcelona")
    assert not analyze.is_internal_promotion("FC Barcelona", "RCD Espanyol Barcelona")
    assert not analyze.is_internal_promotion("SC Fortuna Köln", "1.FC Köln")
    assert not analyze.is_internal_promotion("Fortuna Köln", "1.FC Köln")
    assert not analyze.is_internal_promotion("Atlético de Madrid", "Real Madrid")
    assert not analyze.is_internal_promotion("Deportivo de La Coruña", "Deportivo Alavés")
    assert not analyze.is_internal_promotion("Borussia Dortmund II", "Borussia Mönchengladbach")
    assert not analyze.is_internal_promotion("Fortuna Sittard", "CD Tondela")
    assert not analyze.is_internal_promotion("AS Monaco", "Real Madrid")
    assert not analyze.is_internal_promotion("Sevilla FC", "FC Barcelona")
    assert not analyze.is_internal_promotion(None, "Real Madrid")


def _win(season, window):
    return {"club_id": "100", "club": "X", "league": "GB1", "season": season,
            "season_label": "", "window": window, "n_signings": 1, "n_starter": 1,
            "n_rotation": 0, "weight_sum": 2.0, "n_eff": 1.0, "n_eff_fin": 1.0,
            "window_rating": 5.0, "sporting_rating": 5.5, "financial_rating": 4.25,
            "problems": ["CB"], "validated_problems": ["CB"], "problems_addressed": [],
            "problems_unaddressed": ["CB"], "signings": [], "chronic_unaddressed": [],
            "problem_resolution": None, "window_grade": None}


def test_chronic_tracks_strategy_without_distorting_recruitment_rating():
    windows = [_win(2020, "summer"), _win(2020, "winter")]
    analyze._apply_chronic(None, windows)
    assert windows[0]["chronic_unaddressed"] == []
    assert windows[1]["chronic_unaddressed"] == ["CB"]
    # Dual-Axis keeps raw recruitment window_rating pure; chronic lowers problem_resolution/grade
    assert windows[1]["window_rating"] == 5.0
    assert windows[1]["problem_resolution"] == 0.0
    assert windows[1]["window_grade"] < windows[1]["window_rating"]


def test_problem_resolution_counts_only_validated():
    w = _win(2020, "summer")
    w["problems"] = ["CB", "LW", "RW"]
    w["validated_problems"] = ["CB"]
    w["problems_addressed"] = ["LW", "RW"]
    w["problems_unaddressed"] = ["CB"]
    analyze._apply_chronic(None, [w])
    assert w["problem_resolution"] == 0.0


def test_organically_resolved_requires_slot_count():
    from ftw.problems import ProblemFlag
    ds = Dataset(seasons=[2021])
    c = "100"
    ds.club_name[c] = "TestFC"
    ds.club_league[(c, 2021)] = "GB1"
    ds.matches[(c, 2021)] = 38
    ds.pos_rating_avg[("GB1", 2021, "CB")] = 6.9
    ds.ratings_index[("GB1", 2021)] = rating_index([("CB1", "TestFC", 7.1), ("CB2", "TestFC", 7.0)])
    cb_flag = ProblemFlag(
        group="CB", required=2, starters=1, min_share=0.4, top_min_age=25,
        is_problem=True, club_rating=6.7, league_rating=6.9, rating_below_avg=True,
        has_above_avg_incumbent=False, mv_change_pct=0.0, mv_decline=False,
        aging=False, severity=0.7, validated=True)
    ds.rosters[(c, 2021)] = [player("1", "CB1", "Centre-Back", 3000, c, 2021)]
    assert "CB" not in analyze._organically_resolved(ds, c, 2021, {"CB": cb_flag})
    ds.rosters[(c, 2021)].append(player("2", "CB2", "Centre-Back", 2800, c, 2021))
    assert "CB" in analyze._organically_resolved(ds, c, 2021, {"CB": cb_flag})


def fee(eur, known=True, loan=False, free=False):
    return {"eur": eur, "known": known, "loan": loan, "free": free}


def arrival(pid, name, pos, f, mv, age, season=2020):
    return {"pid": pid, "name": name, "position": pos, "group": None, "age": age,
            "fee": f, "mv_at": mv, "counterpart_club_id": "200",
            "season": season, "league": "GB1"}


def build():
    ds = Dataset(seasons=[2020, 2021])
    c = "100"
    ds.club_name[c] = "TestFC"
    for s in (2019, 2020, 2021):
        ds.club_league[(c, s)] = "GB1"
        ds.matches[(c, s)] = 38
    for s in (2020, 2021):
        ds.rosters[(c, s)] = [
            player("9", "Player X", "Centre-Forward", 3000, c, s),
            player("I", "Filler", "Centre-Forward", 100, c, s),
            player("k", "Keeper", "Goalkeeper", 3400, c, s),
        ]
        ds.squad_mv[(c, s)] = {"9": 40_000_000, "I": 1_000_000, "k": 5_000_000}
        ds.ratings_index[("GB1", s)] = rating_index(
            [("Player X", "TestFC", 7.0), ("Filler", "TestFC", 6.0), ("Keeper", "TestFC", 6.9)])
    ds.rosters[(c, 2019)] = [player("k", "Keeper", "Goalkeeper", 3400, c, 2019)]
    ds.transfers[(c, 2020, "summer")] = {
        "arrivals": [
            arrival("9", "Player X", "Centre-Forward", fee(40_000_000), 40_000_000, 25),
            arrival("L", "Loanee", "Centre-Back", fee(0, loan=True), 5_000_000, 25),
            arrival("Y", "Kid", "Right Winger", fee(5_000_000), 3_000_000, 17),
            arrival("I", "Filler", "Centre-Forward", fee(1_000_000), 1_000_000, 25),
        ],
        "departures": [],
    }
    return ds


def test_loan_to_permanent_stitching():
    ds = Dataset(seasons=[2020, 2021])
    c = "100"
    ds.club_name[c] = "Arsenal FC"
    for s in (2019, 2020, 2021):
        ds.club_league[(c, s)] = "GB1"
        ds.matches[(c, s)] = 38
    ds.rosters[(c, 2019)] = [player("k", "Keeper", "Goalkeeper", 3400, c, 2019)]
    for s in (2020, 2021):
        ds.rosters[(c, s)] = [
            player("k", "Keeper", "Goalkeeper", 3400, c, s),
            player("r", "Raya", "Goalkeeper", 3100, c, s),
        ]
        ds.squad_mv[(c, s)] = {"k": 5_000_000, "r": 35_000_000}
        ds.ratings_index[("GB1", s)] = rating_index([("Keeper", "Arsenal FC", 6.8), ("Raya", "Arsenal FC", 7.1)])
    # Loan in summer 2020 (€3.5m loan fee) -> permanent in summer 2021 (€31.9m)
    ds.transfers[(c, 2020, "summer")] = {
        "arrivals": [arrival("r", "Raya", "Goalkeeper", fee(3_500_000, loan=True), 30_000_000, 27, season=2020)],
        "departures": [],
    }
    ds.transfers[(c, 2021, "summer")] = {
        "arrivals": [arrival("r", "Raya", "Goalkeeper", fee(31_900_000), 35_000_000, 28, season=2021)],
        "departures": [],
    }
    res = analyze.analyze(ds, log=lambda *a, **k: None, bootstrap=False)
    sg = next(s for s in res["signings"] if s.pid == "r")
    assert sg.stitched_loan is True
    assert sg.loan_fee_eur == 3_500_000
    assert sg.fee_eur == 35_400_000                              # loan + permanent combined
    assert [e["season"] for e in sg.season_evals] == [2020, 2021]   # includes loan season!
    assert "loan_to_permanent" in sg.classification


def test_analyze_runs_and_has_dual_axis_structure():
    res = analyze.analyze(build(), log=lambda *a, **k: None, bootstrap=False)
    for key in ("windows", "signings", "rollups", "shrinkage_k",
                "shrinkage_k_sporting", "shrinkage_k_financial", "league_priors"):
        assert key in res
    assert isinstance(res["shrinkage_k"], float)
    assert res["rollups"]["overall_sporting"] is not None
    assert res["rollups"]["overall_financial"] is not None


def test_exclusions_loan_under18_keeps_cheap_flop_at_min_weight():
    # Issue #4: loans & under-18s stay out of permanent signings, while cheap low-minute
    # flops ('I') are RETAINED at minimum ex-ante weight (0.5) to prevent outcome bias.
    res = analyze.analyze(build(), log=lambda *a, **k: None, bootstrap=False)
    pids = {s.pid for s in res["signings"]}
    assert pids == {"9", "I"}
    filler = next(s for s in res["signings"] if s.pid == "I")
    assert filler.weight == pytest.approx(0.5)


def test_kept_signing_dual_axis_scored():
    res = analyze.analyze(build(), log=lambda *a, **k: None, bootstrap=False)
    s = next(s for s in res["signings"] if s.pid == "9")
    assert 0 <= s.sporting_rating <= 10
    assert 0 <= s.financial_rating <= 10
    assert 0 <= s.overall_rating <= 10
