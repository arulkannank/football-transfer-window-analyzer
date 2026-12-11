"""In-memory dataset assembled by collect.py and consumed by the analysis modules.

All keys use string club_ids and int season start-years. Helper accessors keep
the analysis code readable.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field

from .models import PlayerSeason


@dataclass
class Dataset:
    seasons: list[int] = field(default_factory=list)         # window seasons (2019..2025)
    # league/season -> list[{club_id,name,slug}]
    clubs: dict[tuple[str, int], list[dict]] = field(default_factory=dict)
    club_name: dict[str, str] = field(default_factory=dict)
    club_slug: dict[str, str] = field(default_factory=dict)
    club_league: dict[tuple[str, int], str] = field(default_factory=dict)  # (club_id,season)->league
    matches: dict[tuple[str, int], int] = field(default_factory=dict)      # (club_id,season)->matches
    standings: dict[tuple[str, int], dict] = field(default_factory=dict)   # (club_id,season)->{position,points,played}
    rosters: dict[tuple[str, int], list[PlayerSeason]] = field(default_factory=dict)
    squad_mv: dict[tuple[str, int], dict[str, int]] = field(default_factory=dict)  # (club,season)->{pid:mv}
    transfers: dict[tuple[str, int, str], dict] = field(default_factory=dict)  # (club,season,window)->{arr,dep}
    ratings_index: dict[tuple[str, int], dict] = field(default_factory=dict)   # (league,season)->name index
    pos_rating_avg: dict[tuple[str, int, str], float] = field(default_factory=dict)  # (league,season,grp)->avg
    # sale index: pid -> list of {club_id,season,window,fee_eur,fee_known,mv,is_loan}
    departures_by_pid: dict[str, list[dict]] = field(default_factory=dict)
    # Phase B enrichment fields (optional; gracefully degrade when empty):
    allcomp_minutes: dict[tuple[str, int], dict[str, int]] = field(default_factory=dict)
    allcomp_matches: dict[tuple[str, int], int] = field(default_factory=dict)
    injuries: dict[tuple[str, int], dict] = field(default_factory=dict)         # (pid,season)->{games_missed,days,major}
    transfer_dates: dict[tuple[str, str, int, str], str] = field(default_factory=dict)  # (pid,club,season,'in'|'out')->iso

    # -- accessors ----------------------------------------------------------
    def roster(self, club_id: str, season: int) -> list[PlayerSeason]:
        return self.rosters.get((club_id, season), [])

    def player_in_roster(self, pid: str, club_id: str, season: int) -> PlayerSeason | None:
        for p in self.roster(club_id, season):
            if p.pid == pid:
                return p
        return None

    def minutes_at(self, pid: str, club_id: str, season: int) -> int | None:
        p = self.player_in_roster(pid, club_id, season)
        return p.minutes if p else None

    def available_minutes(self, club_id: str, season: int, league: str | None = None) -> int:
        m = self.matches.get((club_id, season))
        if m:
            return m * 90
        # fallback to the league's typical match count
        from config import LEAGUES_BY_CODE
        league = league or self.club_league.get((club_id, season))
        lg = LEAGUES_BY_CODE.get(league)
        return (lg.matches if lg else 38) * 90

    def effective_minutes_and_avail(self, pid: str, club_id: str, season: int,
                                    league: str | None = None) -> tuple[int, int, bool]:
        """Return (played_minutes, available_minutes, used_allcomp).

        Uses all-competitions minutes & total club matches when Phase B enrichment
        is present (so UCL/UEL/cup clubs aren't penalised for league rotation),
        with league values as a safe lower bound; falls back to league-only otherwise."""
        lg_mins = self.minutes_at(pid, club_id, season) or 0
        lg_avail = self.available_minutes(club_id, season, league)
        ac_map = getattr(self, "allcomp_minutes", None) or {}
        ac_matches_map = getattr(self, "allcomp_matches", None) or {}
        ac_club = ac_map.get((club_id, season))
        ac_m = ac_matches_map.get((club_id, season))
        if ac_club is not None and ac_m and ac_m > 0:
            ac_mins = ac_club.get(pid, 0)
            played = max(lg_mins, ac_mins)
            avail = max(lg_avail, ac_m * 90)
            return played, avail, True
        return lg_mins, lg_avail, False

    def injury_info(self, pid: str, season: int) -> dict:
        """Return {'games_missed': int, 'days': int, 'major': bool, ...} for (pid, season)."""
        inj = getattr(self, "injuries", None) or {}
        return inj.get((pid, season), {"games_missed": 0, "days": 0, "major": False})

    def injury_info_for_period(self, pid: str, season: int, *,
                               start_date: _dt.date | None = None,
                               end_date: _dt.date | None = None,
                               period_frac: float = 1.0) -> dict:
        """Date-bounded injury games/days overlapping [start_date, end_date].

        Eliminates cross-club contamination for winter transfers (injuries suffered
        at the previous club in Aug–Dec are NOT credited to the buying club in Jan–May).
        Falls back gracefully to season totals when full-season or when events lack dates."""
        rec = self.injury_info(pid, season)
        if start_date is None and end_date is None:
            return rec
        events = rec.get("events")
        if not events:
            # No event-level dates (e.g. legacy cache or synthetic test): prorate cleanly
            f = max(0.0, min(1.0, period_frac))
            gm = int(round((rec.get("games_missed") or 0) * f))
            dy = int(round((rec.get("days") or 0) * f))
            return {"games_missed": gm, "days": dy, "major": dy >= 45 or gm >= 10}

        from . import util
        win_start = start_date or _dt.date(season, 8, 15)
        win_end = end_date or _dt.date(season + 1, 5, 20)
        if win_end < win_start:
            return {"games_missed": 0, "days": 0, "major": False}

        tot_games = 0.0
        tot_days = 0.0
        for ev in events:
            ev_from = util.parse_date(ev.get("from"))
            ev_until = util.parse_date(ev.get("until"))
            ev_days = int(ev.get("days") or 0)
            ev_games = int(ev.get("games_missed") or 0)
            if ev_from is None and ev_until is None:
                f = max(0.0, min(1.0, period_frac))
                tot_games += ev_games * f
                tot_days += ev_days * f
                continue
            if ev_from is None:
                ev_from = ev_until - _dt.timedelta(days=max(1, ev_days))
            if ev_until is None:
                ev_until = ev_from + _dt.timedelta(days=max(1, ev_days))
            if ev_until < ev_from:
                ev_from, ev_until = ev_until, ev_from
            ov_start = max(ev_from, win_start)
            ov_end = min(ev_until, win_end)
            if ov_end < ov_start:
                continue
            span = max(1, (ev_until - ev_from).days + 1)
            ov = (ov_end - ov_start).days + 1
            frac = min(1.0, ov / span)
            tot_games += ev_games * frac
            tot_days += ev_days * frac

        gm_i = int(round(tot_games))
        dy_i = int(round(tot_days))
        return {"games_missed": gm_i, "days": dy_i, "major": dy_i >= 45 or gm_i >= 10}

    def transfer_date(self, pid: str, club_id: str, season: int,
                      direction: str = "in") -> _dt.date | None:
        """Return exact transfer date (if Phase B dates were enriched) for arrival/exit."""
        dates = getattr(self, "transfer_dates", None) or {}
        iso = dates.get((pid, club_id, season, direction))
        if not iso:
            return None
        from . import util
        return util.parse_date(iso)

    @staticmethod
    def season_fraction_for_date(date: _dt.date | None, season: int, *,
                                 is_arrival: bool, fallback_window: str) -> float:
        """Fraction of `season` (Aug 15 -> May 20) the player was available.

        Uses exact transfer date when present (so a Jan 31 deadline arrival gets
        ~0.39 instead of a fixed 0.50, and a Sep 1 arrival gets ~0.94); falls back
        to 0.50 for winter and 1.0 for summer when exact date is unavailable."""
        if date is None:
            return 0.50 if fallback_window == "winter" else 1.0
        s_start = _dt.date(season, 8, 15)
        s_end = _dt.date(season + 1, 5, 20)
        span = float((s_end - s_start).days)
        if is_arrival:
            if date <= _dt.date(season, 8, 20):
                return 1.0
            if date >= s_end:
                return 0.15
            return round(max(0.15, min(1.0, (s_end - date).days / span)), 3)
        # departure during season
        if date <= s_start:
            return 0.15
        if date >= s_end:
            return 1.0
        return round(max(0.15, min(1.0, (date - s_start).days / span)), 3)

    def mv_in_season(self, pid: str, club_id: str, season: int) -> int | None:
        return self.squad_mv.get((club_id, season), {}).get(pid)

    def rating(self, league: str, season: int, name: str, team_name: str | None = None,
               minutes: int | None = None):
        idx = self.ratings_index.get((league, season))
        if not idx:
            return None
        from . import sofa
        return sofa.lookup_rating(idx, name, team_name, tm_minutes=minutes)

    def pos_avg_rating(self, league: str, season: int, group: str) -> float | None:
        return self.pos_rating_avg.get((league, season, group))

    # Transfermarkt pseudo-club IDs that represent release/retirement rather than a sale
    NON_SALE_CLUB_IDS = frozenset({"515", "123"})   # 515=Without Club, 123=Retired

    def departure_of(self, pid: str, club_id: str, after_season: int,
                     after_window: str | None = None,
                     from_club_id: str | None = None) -> dict | None:
        """Earliest permanent departure of pid from club_id after arrival.

        Also catches same-window permanent 'buy-and-flip' sales (e.g. a loan option
        exercised and immediately resold to a third club in the same summer window)
        when the departure is a disclosed paid sale to a distinct market club."""
        start_key = (after_season, 1 if after_window == "winter" else 0)
        best = None
        for d in self.departures_by_pid.get(pid, []):
            if d["club_id"] != club_id:
                continue
            if d.get("is_loan"):
                continue
            d_key = (d["season"], 1 if d["window"] == "winter" else 0)
            if after_window is not None:
                if d_key < start_key:
                    continue
                if d_key == start_key:
                    # Same-window move: accept ONLY genuine paid permanent resale to another club
                    to_cid = d.get("to_club_id")
                    is_buy_and_flip = bool(
                        to_cid is not None
                        and to_cid not in self.NON_SALE_CLUB_IDS
                        and (from_club_id is None or to_cid != from_club_id)
                        and d.get("fee_known") and (d.get("fee_eur") or 0) > 0
                    )
                    if not is_buy_and_flip:
                        continue
            else:
                if d["season"] < after_season:
                    continue
            if best is None or d_key < (best["season"], 1 if best["window"] == "winter" else 0):
                best = d
        return best

    def sale_of(self, pid: str, club_id: str, after_season: int,
                after_window: str | None = None) -> dict | None:
        """Backwards-compatible alias for departure_of()."""
        return self.departure_of(pid, club_id, after_season, after_window=after_window)
