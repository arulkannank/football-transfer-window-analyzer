"""Data models for the pipeline. Kept simple & JSON-serializable."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class PlayerSeason:
    """A player's record for one club in one season (from the performance page)."""
    pid: str
    name: str
    position: str          # raw TM position, e.g. 'Centre-Back'
    group: str             # fine slot: GK/RB/LB/CB/MID/LW/RW/CF
    age: Optional[int]
    minutes: int
    club_id: str
    season: int            # season start year (2023 == 23/24)
    league: str


@dataclass
class ClubSeason:
    club_id: str
    name: str
    slug: str
    league: str
    season: int
    matches_played: int            # actual league matches (minutes denominator/90)
    roster: list[PlayerSeason] = field(default_factory=list)


@dataclass
class TransferMove:
    """One leg of a player's transfer history (purchase or sale)."""
    pid: str
    date_iso: Optional[str]
    season: Optional[str]          # TM label like '23/24'
    from_club_id: Optional[str]
    to_club_id: Optional[str]
    fee_eur: Optional[int]
    fee_known: bool
    is_loan: bool
    is_free: bool
    mv_at_eur: Optional[int]       # market value at the time of the move


@dataclass
class Signing:
    """A tracked incoming transfer for one club, the unit we score."""
    pid: str
    name: str
    position: str
    group: str
    age_at_signing: Optional[int]
    club_id: str
    league: str
    season: int                    # season the signing belongs to (start year)
    window: str                    # 'summer' | 'winter'
    fee_eur: Optional[int]
    fee_known: bool
    is_loan: bool
    is_free: bool
    mv_at_purchase: Optional[int]
    from_club_id: Optional[str]
    date_iso: Optional[str]
    # filled later:
    classification: list[str] = field(default_factory=list)
    is_starter_signing: bool = False        # starter-type vs rotation-type rubric
    addressed_problem: bool = False
    # sale (if any) — from transfer history:
    sale_date_iso: Optional[str] = None
    sale_fee_eur: Optional[int] = None
    sale_fee_known: bool = False
    sale_to_club_id: Optional[str] = None
    # loan-to-permanent stitching metadata:
    stitched_loan: bool = False
    loan_fee_eur: int = 0
    spell_start_season: Optional[int] = None
    spell_start_window: Optional[str] = None
    mv_at_entry: Optional[int] = None       # MV when player first arrived (loan or perm)
    # per-season evaluations and Dual-Axis scores:
    season_evals: list[dict] = field(default_factory=list)
    sporting_rating: Optional[float] = None          # Axis 1: fee-blind on-pitch impact (0..10)
    sporting_raw_unadjusted: Optional[float] = None  # Axis 1 before injury relief (for audit/UI)
    financial_rating: Optional[float] = None         # Axis 2: age/macro-adjusted financial ROI (0..10)
    overall_rating: Optional[float] = None           # Composite blend (0..10)
    net_value_eur: Optional[int] = None              # Realized profit or residual MV - total fee
    weight: float = 1.0                              # Ex-ante investment weight (no outcome leakage)
    successful_seasons: int = 0                      # spell seasons with >= 40% minutes (descriptive)
    cumulative_impact: float = 0.0                   # WAR-like elite-starter season-equivalents
    injury_games_missed: int = 0                     # total date-bounded injury-missed games over spell
    injury_days: int = 0                             # total date-bounded injury days over spell
    used_allcomp: bool = False                       # True if all-competitions minutes were used
    spell_status: str = "active"                     # active | sold | released | relegated | loaned_out
    loan_out_seasons: int = 0                        # contracted seasons spent away while club in top-flight
    is_mature: bool = True                           # True when >= 3 seasons elapsed since signing
    financial_confidence: str = "high"               # high (known fee) | low (unknown fee, MV-only)

    def to_dict(self) -> dict:
        return asdict(self)
