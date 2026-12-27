from datetime import date
from typing import Literal

from schemas.base import CamelModel


Device = Literal["desktop", "mobile"]


class AnalyticsFilters(CamelModel):
    owner_id: int
    date_from: date
    date_to: date
    site_id: str | None = None
    scenario_id: str | None = None
    device: Device | None = None


class FunnelFilters(AnalyticsFilters):
    site_id: str
    scenario_id: str
    config_version: int


class ScenarioStats(CamelModel):
    site_id: str
    scenario_id: str
    name: str
    is_deleted: bool
    started_runs: int
    skipped_runs: int
    completed_runs: int
    completion_rate: float


class AnalyticsSummary(CamelModel):
    period_from: date
    period_to: date
    started_runs: int
    skipped_runs: int
    completed_runs: int
    completion_rate: float | None
    scenarios: list[ScenarioStats]


class TimeseriesPoint(CamelModel):
    day: date
    started_runs: int
    skipped_runs: int
    completed_runs: int


class Timeseries(CamelModel):
    points: list[TimeseriesPoint]


class FunnelStep(CamelModel):
    step_id: str
    title: str
    shown_runs: int
    completed_runs: int
    shown_rate: float | None


class Funnel(CamelModel):
    site_id: str
    scenario_id: str
    scenario_name: str
    config_version: int
    started_runs: int
    steps: list[FunnelStep]