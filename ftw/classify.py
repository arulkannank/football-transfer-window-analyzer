"""Transfer classification.

A signing can carry several labels. The rubric bucket (starter-type vs
rotation-type) and the window weight (2 vs 1) follow from them.

Labels
  addresses_problem  : bought into a flagged problem position (no prior starter)
  improves_problem   : bought into a position whose avg rating trails the league
  replaces_sold      : same position group as a player sold in the same season
  significant_outlay : fee > 1.25x the club's average spend per transfer
  rotation_option    : age > 26, non-problem area, fee < 0.5x avg spend

Bucket
  rotation-type (weight 1) when the signing is a clear low-investment depth buy
  (labelled rotation_option, or simply cheap < 0.5x avg in a non-problem area
  that neither replaces a sale nor improves a weak position). Everything else is
  starter-type (weight 2).
"""
from __future__ import annotations

import config
from . import util
from .dataset import Dataset
from .models import Signing
from .problems import ProblemFlag

ROTATION_MIN_AGE = 24          # squad-player age floor for a rotation-option buy
ROTATION_MAX_SPEND_RATIO = 1.2  # a transfer >= this x the club's avg spend is never rotation


def compute_avg_spend(ds: Dataset) -> dict[str, float]:
    """{club_id: average spend per permanent incoming transfer} over the period.

    Excludes loans / end-of-loan returns, under-18s, and internal academy
    promotions (which previously diluted average spend by 2x-7x as €0 deals).
    Permanent frees count as €0; unknown-fee deals are excluded from the count."""
    spend: dict[str, list[int]] = {}
    for (club_id, season, window), tr in ds.transfers.items():
        cname = ds.club_name.get(club_id)
        for a in tr.get("arrivals", []):
            fee = a.get("fee", {})
            if fee.get("loan"):
                continue
            age = a.get("age")
            if age is not None and age < 18:
                continue
            if not (fee.get("known") and (fee.get("eur") or 0) > 0) and util.is_internal_promotion(
                a.get("counterpart_club_name"), cname
            ):
                continue
            if fee.get("known"):
                spend.setdefault(club_id, []).append(fee.get("eur") or 0)
    return {c: (sum(v) / len(v)) for c, v in spend.items() if v}


REGULAR_SHARE = 0.40   # a departing player worth "replacing" was at least a regular


def departed_groups(ds: Dataset, club_id: str, season: int) -> dict[str, int]:
    """{slot: count} of *regulars* sold by the club across both windows of season.

    Only counts a sale as creating a replacement need if the departing player was
    at least a rotation-regular (>=40% league / ~35% all-comp minutes) the prior
    season — otherwise selling fringe players makes every signing a 'replacement'."""
    prev = season - 1
    league = ds.club_league.get((club_id, prev)) or ds.club_league.get((club_id, season))
    out: dict[str, int] = {}
    for window in config.WINDOWS:
        tr = ds.transfers.get((club_id, season, window))
        if not tr:
            continue
        for d in tr.get("departures", []):
            if d.get("fee", {}).get("loan"):
                continue                      # a loan-out isn't a sale to replace
            p = ds.player_in_roster(d["pid"], club_id, prev)
            if not p:
                continue
            mins, avail, used_ac = ds.effective_minutes_and_avail(p.pid, club_id, prev, league)
            thr = REGULAR_SHARE * (0.75 / 0.85) if used_ac else REGULAR_SHARE
            if not avail or mins / avail < thr:
                continue
            out[p.group] = out.get(p.group, 0) + 1
    return out


def classify(signing: Signing, flags: dict[str, ProblemFlag],
             avg_spend: float | None, sold_groups: dict[str, int]) -> None:
    """Mutate `signing`: set classification labels, bucket, weight."""
    g = signing.group
    flag = flags.get(g)
    fee = signing.fee_eur if (signing.fee_known and signing.fee_eur is not None) else None

    labels: list[str] = []
    addresses = bool(flag and flag.is_problem)
    improves = bool(flag and flag.rating_below_avg)
    replaces = sold_groups.get(g, 0) > 0
    if addresses:
        labels.append("addresses_problem")
    if improves:
        labels.append("improves_problem")
    if replaces:
        labels.append("replaces_sold")

    sig_outlay = bool(avg_spend and fee is not None and fee > 1.25 * avg_spend)
    if sig_outlay:
        labels.append("significant_outlay")

    cheap = bool(avg_spend is not None and fee is not None and fee < 0.5 * avg_spend)
    # free signings (fee known == 0) count as cheap regardless of avg
    if signing.is_free or (signing.fee_known and (signing.fee_eur or 0) == 0):
        cheap = True
    non_problem = not addresses
    # the slot is already well covered if an existing player there rates above the
    # league average -> a new signing in it is depth, not a starter need
    covered = bool(flag and flag.has_above_avg_incumbent)

    # an expensive buy (>= 1.2x the club's average spend) is never rotation,
    # even into a well-covered slot — the outlay signals a starter intent
    expensive = bool(avg_spend and fee is not None
                     and fee >= ROTATION_MAX_SPEND_RATIO * avg_spend)
    rotation_option = bool(
        non_problem and not expensive and (
            ((signing.age_at_signing or 0) > ROTATION_MIN_AGE and cheap)  # older, cheap depth
            or covered                                                    # slot well covered
        ))
    # Young (<= ROTATION_MIN_AGE) cheap non-need squad prospects are also rotation/depth
    # rather than immediate starting-XI buys (keeps ROTATION_MIN_AGE meaningful while
    # avoiding inflating the starter share to ~88%).
    depth_prospect = bool(
        non_problem and not expensive and not rotation_option
        and cheap and (signing.age_at_signing is not None and signing.age_at_signing <= ROTATION_MIN_AGE)
    )
    if rotation_option:
        labels.append("rotation_option")
    elif depth_prospect:
        labels.append("depth_prospect")

    # Descriptive bucket (scoring & aggregation use continuous ex-ante fee weights):
    # addressing/improving a problem OR replacing a sold regular is always starter-type;
    # otherwise covered-slot, veteran cheap depth, or cheap youth depth is rotation-type.
    is_rotation = (not addresses and not improves and not replaces) and (rotation_option or depth_prospect)
    signing.classification = labels or ["squad_addition"]
    signing.addressed_problem = addresses
    signing.is_starter_signing = not is_rotation
    signing.weight = 2.0 if signing.is_starter_signing else 1.0
