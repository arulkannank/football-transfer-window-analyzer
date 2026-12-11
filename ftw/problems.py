"""Problem-position detection.

Problems are diagnosed per formation *slot* (GK/RB/LB/CB/MID/LW/RW/CF), each with a
required number of starters (SLOT_REQUIRED) describing a standard XI, from the
PRIOR season (Y-1):

  PRIMARY  flag: fewer than the required number of players in a slot reached
                 STARTER_MINUTES_SHARE (65%) of available league minutes -> not
                 enough nailed-on starters for that slot.
  VALIDATION layers (corroborate / raise severity), all per league:
    1. rating  : the slot's avg rating is below the league avg for that slot
    2. value   : the slot's total market value fell > DECLINING_VALUE_PCT YoY
    3. age     : the most-used player in the slot is older than 33 (least weight)

Also exposes `has_above_avg_incumbent` — whether any existing player in the slot
already rates above the league average there (the slot is well covered, so a new
signing in it is depth/rotation rather than a need).
"""
from __future__ import annotations

from dataclasses import dataclass

import config
from .dataset import Dataset


GROUPS = config.SLOTS          # ("GK","RB","LB","CB","MID","LW","RW","CF")
AGING_AGE = 33


@dataclass
class ProblemFlag:
    group: str                 # slot code
    required: int
    starters: int              # how many reached the minutes threshold
    min_share: float           # share of the Nth-most-used player (N = required)
    top_min_age: int | None
    is_problem: bool
    club_rating: float | None
    league_rating: float | None
    rating_below_avg: bool
    has_above_avg_incumbent: bool
    mv_change_pct: float | None
    mv_decline: bool
    aging: bool
    severity: float
    validated: bool
    formation: str = "4-3-3"


def _eff_share(ds: Dataset, pid: str, club_id: str, season: int,
               league: str | None) -> tuple[float, float, bool]:
    """Return (injury_adjusted_share, starter_threshold, used_allcomp) for squad diagnosis.

    Uses Phase B all-competitions minutes + 50% injury denominator relief (floored at 50%)
    so a cup-rotated or mid-season-injured incumbent starter isn't falsely flagged as a gap."""
    mins, avail, used_ac = ds.effective_minutes_and_avail(pid, club_id, season, league)
    if not avail:
        return 0.0, config.STARTER_MINUTES_SHARE, used_ac
    inj = ds.injury_info(pid, season)
    gm = int(inj.get("games_missed") or 0)
    inj_mins = min(avail, gm * 90.0) if gm > 0 else 0.0
    adj_avail = max(0.50 * avail, avail - 0.50 * inj_mins)
    share = mins / adj_avail if adj_avail > 0 else 0.0
    # Match scoring.py all-comp bar scaling (0.75 / 0.85 * 0.65 ~= 0.574)
    thr = (config.STARTER_MINUTES_SHARE * (0.75 / 0.85)) if used_ac else config.STARTER_MINUTES_SHARE
    return share, thr, used_ac


def infer_formation(ds: Dataset, club_id: str, prev_season: int,
                    league: str | None = None) -> tuple[str, dict[str, int]]:
    """Infer the club's primary formation from prior-season minutes by slot.

    Picks the canonical template in `config.FORMATIONS` with smallest L1 distance
    to the club's actual `slot_minutes / available_minutes` vector (with a small
    tie-break bias toward 4-3-3 when squads are sparse/synthetic)."""
    roster = ds.roster(club_id, prev_season)
    if not roster:
        return "4-3-3", dict(config.SLOT_REQUIRED)
    # Use all-comp minutes when available so European/cup lineups inform formation
    shares = {g: 0.0 for g in GROUPS}
    tot_share = 0.0
    for p in roster:
        mins, avail, _ = ds.effective_minutes_and_avail(p.pid, club_id, prev_season, league)
        if not avail:
            continue
        sh = mins / avail
        tot_share += sh
        if p.group in shares:
            shares[p.group] += sh
    # Sparse/synthetic fixture (< 4 full XI equivalents) -> default 4-3-3
    if tot_share < 4.0:
        return "4-3-3", dict(config.SLOT_REQUIRED)

    best_name, best_dist = "4-3-3", float("inf")
    for name, tmpl in config.FORMATIONS.items():
        dist = sum(abs(shares.get(g, 0.0) - tmpl.get(g, 0)) for g in GROUPS)
        # Mild preference for 4-3-3 on near-ties so marginal fluctuations don't flip templates
        if name == "4-3-3":
            dist -= 0.15
        if dist < best_dist:
            best_dist = dist
            best_name = name
    return best_name, dict(config.FORMATIONS[best_name])


def _group_total_mv(ds: Dataset, club_id: str, season: int, group: str) -> int | None:
    mvs = ds.squad_mv.get((club_id, season))
    if not mvs:
        return None
    total, n = 0, 0
    for p in ds.roster(club_id, season):
        if p.group == group and p.pid in mvs:
            total += mvs[p.pid]
            n += 1
    return total if n else None


def _club_slot_rating(ds: Dataset, league: str, club_id: str, season: int,
                      club_name: str, slot: str, league_r: float | None) -> tuple:
    """Minutes-weighted slot rating, and whether any player beats the league avg."""
    num = den = 0.0
    above = False
    for p in ds.roster(club_id, season):
        if p.group != slot:
            continue
        r = ds.rating(league, season, p.name, club_name, minutes=p.minutes)
        if r is None:
            continue
        if league_r is not None and p.minutes > 0 and r > league_r:
            above = True
        w = max(p.minutes, 1)
        num += r * w
        den += w
    return (num / den if den else None), above


def detect(ds: Dataset, club_id: str, season: int) -> dict[str, ProblemFlag]:
    """Problem flags for the window of `season` (diagnosed on season-1)."""
    prev = season - 1
    league = ds.club_league.get((club_id, prev)) or ds.club_league.get((club_id, season))
    club_name = ds.club_name.get(club_id, "")
    avail = ds.available_minutes(club_id, prev, league)
    roster = ds.roster(club_id, prev)
    formation, slot_req = infer_formation(ds, club_id, prev, league)
    flags: dict[str, ProblemFlag] = {}
    for g in GROUPS:
        if not roster:
            continue                      # no prior-season data -> cannot diagnose
        required = slot_req.get(g, 0)
        members_with_share = []
        for p in roster:
            if p.group == g:
                sh, thr, _ = _eff_share(ds, p.pid, club_id, prev, league)
                members_with_share.append((p, sh, thr))
        members_with_share.sort(key=lambda x: x[1], reverse=True)
        # the Nth-most-used player (N = required starters) sets the bar:
        if required <= 0:
            min_share = members_with_share[0][1] if members_with_share else 0.0
        else:
            min_share = members_with_share[required - 1][1] if len(members_with_share) >= required else 0.0
        starters = sum(1 for _p, sh, thr in members_with_share if sh >= thr)
        top_age = members_with_share[0][0].age if members_with_share else None
        is_problem = required > 0 and starters < required

        league_r = ds.pos_avg_rating(league, prev, g) if league else None
        club_r, above_incumbent = _club_slot_rating(
            ds, league, club_id, prev, club_name, g, league_r) if league else (None, False)
        rating_below = bool(required > 0 and club_r is not None and league_r is not None and club_r < league_r)

        mv_now = _group_total_mv(ds, club_id, prev, g)
        mv_prev = _group_total_mv(ds, club_id, prev - 1, g)
        mv_pct = None
        if mv_now is not None and mv_prev:
            mv_pct = (mv_now - mv_prev) / mv_prev
        mv_decline = bool(mv_pct is not None and mv_pct < config.DECLINING_VALUE_PCT)

        aging = bool(top_age is not None and top_age > AGING_AGE)

        severity = 0.0
        if is_problem:
            severity = 0.4 + 0.3 * rating_below + 0.2 * mv_decline + 0.1 * aging
        validated = is_problem and (rating_below or mv_decline or aging)

        flags[g] = ProblemFlag(
            group=g, required=required, starters=starters,
            min_share=round(min_share, 3), top_min_age=top_age,
            is_problem=is_problem, club_rating=club_r, league_rating=league_r,
            rating_below_avg=rating_below, has_above_avg_incumbent=above_incumbent,
            mv_change_pct=mv_pct, mv_decline=mv_decline,
            aging=aging, severity=round(severity, 3), validated=validated,
            formation=formation)
    return flags
