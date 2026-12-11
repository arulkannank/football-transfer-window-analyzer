import datetime as dt

from ftw import tm, util


def test_parse_money_fee():
    assert util.parse_money("€90.00m")["eur"] == 90_000_000
    assert util.parse_money("€450k")["eur"] == 450_000
    m = util.parse_money("€90.00m")
    assert m["known"] and not m["loan"] and not m["free"]


def test_parse_money_free_loan_unknown():
    free = util.parse_money("free transfer")
    assert free["free"] and free["eur"] == 0 and free["known"]
    loan = util.parse_money("loan transfer")
    assert loan["loan"] and loan["eur"] == 0 and loan["known"]
    for blank in ("-", "?", "", None):
        assert util.parse_money(blank)["known"] is False


def test_parse_money_loan_with_fee():
    m = util.parse_money("Loan fee:€2.00m")
    assert m["loan"] and m["known"] and m["eur"] == 2_000_000


def test_parse_mv():
    assert util.parse_mv("€75.00m") == 75_000_000
    assert util.parse_mv("€800k") == 800_000
    assert util.parse_mv("-") is None


def test_norm_name_accents():
    assert util.norm_name("Jérémy Doku") == "jeremy doku"
    assert util.norm_name("N'Golo Kanté") == "n golo kante"
    assert util.norm_name("Łukasz Fabiański") == "lukasz fabianski"
    assert util.norm_name("Đorđe Petrović") == "dorde petrovic"
    assert util.norm_name("Martin Ødegaard") == "martin odegaard"
    assert util.norm_name("Pascal Groß") == "pascal gross"


def test_sofa_team_aware_matching():
    from ftw import sofa
    idx = sofa.build_rating_index([
        {"name": "Kim Min-jae", "team": "FC Bayern München", "rating": 7.16, "minutes": 1970},
        {"name": "Gabriel Magalhães", "team": "Arsenal", "rating": 7.01, "minutes": 3417},
        {"name": "Gabriel Jesus", "team": "Arsenal", "rating": 7.07, "minutes": 2074},
        {"name": "Mykhailo Mudryk", "team": "Chelsea", "rating": 6.53, "minutes": 661},
        {"name": "Max Kilman", "team": "West Ham United", "rating": 6.94, "minutes": 3349},
        {"name": "Pedro", "team": "AS Roma", "rating": 6.94, "minutes": 1508},
    ])
    # reversed order
    assert sofa.lookup_rating(idx, "Min-jae Kim", "Bayern Munich", tm_minutes=1970) == 7.16
    # mononym disambiguated by minutes on same team
    assert sofa.lookup_rating(idx, "Gabriel", "Arsenal FC", tm_minutes=3411) == 7.01
    # spelling variant / nickname on same team
    assert sofa.lookup_rating(idx, "Mykhaylo Mudryk", "Chelsea FC", tm_minutes=660) == 6.53
    assert sofa.lookup_rating(idx, "Maximilian Kilman", "West Ham United", tm_minutes=3349) == 6.94
    # NEVER cross-team surname false match (João Pedro Cagliari -> Pedro Roma)
    assert sofa.lookup_rating(idx, "João Pedro", "Cagliari Calcio", tm_minutes=2500) is None


def test_tm_duplicate_pid_prefers_permanent_over_end_of_loan():
    from bs4 import BeautifulSoup
    html = """
    <table class="items">
      <thead><tr><th></th><th>Player</th><th>Age</th><th>Left</th><th>Market value</th><th>Fee</th></tr></thead>
      <tbody>
        <tr>
          <td></td>
          <td><table class="inline-table"><tr><td class="hauptlink"><a href="/p/profil/spieler/999">Casadei</a></td></tr><tr><td>Central Midfield</td></tr></table></td>
          <td>20</td>
          <td><a href="/c/startseite/verein/515" title="Without ClubWithout Club"></a><a href="/c/startseite/verein/515" title="Without Club">Without Club</a></td>
          <td>€10.00m</td>
          <td>End of loan31/05/2023</td>
        </tr>
        <tr>
          <td></td>
          <td><table class="inline-table"><tr><td class="hauptlink"><a href="/p/profil/spieler/999">Casadei</a></td></tr><tr><td>Central Midfield</td></tr></table></td>
          <td>20</td>
          <td><a href="/inter/startseite/verein/46" title="Inter"></a><a href="/inter/startseite/verein/46" title="Inter">Inter</a></td>
          <td>€10.00m</td>
          <td>€14.86m</td>
        </tr>
      </tbody>
    </table>
    """
    soup = BeautifulSoup(html, "html.parser")
    rows = tm._transfer_rows(soup.select_one("table"), "GB1", 2022, incoming=True)
    assert len(rows) == 1
    assert rows[0]["fee"]["eur"] == 14_860_000
    assert rows[0]["fee"]["loan"] is False
    assert rows[0]["counterpart_club_name"] == "Inter"


def test_window_of():
    assert util.window_of(dt.date(2023, 1, 15)) == "winter"
    assert util.window_of(dt.date(2023, 2, 1)) == "winter"
    assert util.window_of(dt.date(2023, 8, 5)) == "summer"
    assert util.window_of(None) == "summer"


def test_season_helpers():
    assert util.season_label(2023) == "23/24"
    assert util.season_end_date(2023) == dt.date(2024, 6, 30)


def test_parse_minutes():
    assert util.parse_minutes("2.788'") == 2788
    assert util.parse_minutes("-") == 0


def test_mv_at():
    pts = [(dt.date(2020, 1, 1), 10), (dt.date(2021, 1, 1), 20), (dt.date(2022, 1, 1), 30)]
    assert tm.mv_at(pts, dt.date(2021, 6, 1)) == 20      # most recent on/before
    assert tm.mv_at(pts, dt.date(2019, 1, 1)) == 10      # before first -> earliest
    assert tm.mv_at(pts, dt.date(2025, 1, 1)) == 30


def test_club_and_player_ids():
    assert util.club_id_from_href("/leipzig/transfers/verein/23826/saison_id/2023") == "23826"
    assert util.player_id_from_href("/ederson/profil/spieler/238223") == "238223"
