from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any


@dataclass
class HorseEntry:
    horse_no: int
    horse_name: str
    horse_code: str | None = None               # BrandNo e.g. "H180"
    draw: int | None = None
    rating: int | None = None
    rating_change: int | None = None         # Rtg.+/- : rating trend
    weight: int | None = None
    overweight: int | None = None             # Over Wt. (declared overweight)
    jockey: str | None = None
    trainer: str | None = None
    recent_runs: list[str] = field(default_factory=list)
    course_distance_record: str | None = None
    distance_record: str | None = None
    surface_record: str | None = None
    body_weight: int | None = None
    body_weight_change: int | None = None     # Wt.+/- vs declaration
    best_time: str | None = None              # Best time at this distance
    age: int | None = None                    # Horse age
    sex: str | None = None                    # G=gelding, C=colt, M=mare
    days_since_run: int | None = None         # Days since last race
    season_stakes: str | None = None          # Prize money this season
    class_change: str | None = None
    distance_change: str | None = None
    equipment_change: str | None = None
    barrier_trials: str | None = None
    trackwork: str | None = None
    vet_record: str | None = None
    last_race_incidents: list[str] = field(default_factory=list)
    running_style: str | None = None
    win_odds: float | None = None
    place_odds: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HorseEntry":
        allowed = {item.name for item in fields(cls)}
        payload = {key: value for key, value in data.items() if key in allowed}
        return cls(**payload)


@dataclass
class Race:
    race_date: str
    race_no: int
    venue: str
    surface: str
    rail_position: str
    distance: int
    class_level: str
    going: str
    race_name: str | None = None
    entries: list[HorseEntry] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Race":
        entries = [HorseEntry.from_dict(item) for item in data.get("entries", [])]
        allowed = {item.name for item in fields(cls)}
        payload = {key: value for key, value in data.items() if key in allowed and key != "entries"}
        return cls(**payload, entries=entries)


@dataclass
class HorseAnalysis:
    horse_no: int
    horse_name: str
    win_score: float
    place_score: float
    value_score: float
    risk_score: float
    positive_tags: list[str] = field(default_factory=list)
    risk_tags: list[str] = field(default_factory=list)
    short_reason: str = ""


@dataclass
class RaceAnalysis:
    race: Race
    missing_fields: list[str]
    race_context: str
    key_factors: list[str]
    pace_summary: str
    pace_beneficiaries: list[str]
    pace_risks: list[str]
    horse_analyses: list[HorseAnalysis]
    place_q_ranking: list[HorseAnalysis] | None = None  # 位置Q多样化排名
    qp_recommendation: dict | None = None                # 位置Q配对推荐
