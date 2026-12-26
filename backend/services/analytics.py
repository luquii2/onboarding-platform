from datetime import datetime, time, timezone

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import distinct_on

from models import Event, Site
from schemas.analytics import AnalyticsFilters, FunnelFilters


def select_runs(filters: AnalyticsFilters) -> Select:
    start = datetime.combine(
        filters.date_from, time.min, tzinfo=timezone.utc
    )

    end = datetime.combine(
        filters.date_to, time.min, tzinfo=timezone.utc
    )

    starts = (
        select(
            Event.site_id,
            Event.run_id,
            Event.scenario_id,
            Event.config_version,
            Event.device,
            Event.occurred_at.label("started_at"),
        )
        .join(Site, Site.id == Event.site_id)
        .where(
            Site.owner_id == filters.owner_id,
            Event.name == "tour_started",
            Event.occurred_at < end,
        )
        .ext(distinct_on(Event.site_id, Event.run_id))
        .order_by(
            Event.site_id,
            Event.run_id,
            Event.occurred_at,
            Event.id,
        )
    )

    if filters.site_id is not None:
        starts = starts.where(Event.site_id == filters.site_id)

    first = starts.subquery("first_starts")

    runs = select(first).where(first.c.started_at >= start)

    if filters.scenario_id is not None:
        runs = runs.where(
            first.c.scenario_id == filters.scenario_id
        )

    if filters.device is not None:
        runs = runs.where(first.c.device == filters.device)

    if isinstance(filters, FunnelFilters):
        runs = runs.where(
            first.c.config_version == filters.config_version
        )

    return runs


def select_run_events(filters: AnalyticsFilters) -> Select:
    runs = select_runs(filters).subquery("runs")

    return (
        select(Event, runs.c.started_at)
        .join(
            runs,
            (Event.site_id == runs.c.site_id)
            & (Event.run_id == runs.c.run_id)
            & (Event.scenario_id == runs.c.scenario_id)
            & (Event.config_version == runs.c.config_version),
        )
        .where(Event.occurred_at >= runs.c.started_at)
    )