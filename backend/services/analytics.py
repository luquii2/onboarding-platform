from datetime import datetime, time, timedelta, timezone

from sqlalchemy import Date, Select, case, cast, func, select
from sqlalchemy.dialects.postgresql import JSONPATH, distinct_on
from sqlalchemy.orm import Session

from api.errors import api_error
from models import Event, ProjectDraft, Publication, Site
from schemas.analytics import (
    AnalyticsFilters,
    AnalyticsSummary,
    Funnel,
    FunnelFilters,
    FunnelStep,
    ScenarioStats,
    Timeseries,
    TimeseriesPoint,
)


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

def run_outcomes(filters: AnalyticsFilters):
    return (
        select_run_events(filters)
        .where(
            Event.name.in_(
                ["tour_started", "tour_completed", "tour_skipped"]
            )
        )
        .ext(distinct_on(Event.site_id, Event.run_id))
        .order_by(
            Event.site_id,
            Event.run_id,
            Event.name == "tour_started",
            Event.occurred_at,
            Event.id,
        )
        .subquery("outcomes")
    )

def metrics(runs):
    return (
        func.count().label("started"),
        func.count().filter(
            runs.c.name == "tour_completed"
        ).label("completed"),
        func.count().filter(
            runs.c.name == "tour_skipped"
        ).label("skipped"),
    )

def build_summary(
    db: Session,
    filters: AnalyticsFilters,
) -> AnalyticsSummary:
    runs = run_outcomes(filters)

    stats = (
        select(
            runs.c.site_id,
            runs.c.scenario_id,
            func.max(runs.c.config_version).label("version"),
            *metrics(runs),
        )
        .group_by(runs.c.site_id, runs.c.scenario_id)
        .subquery("stats")
    )

    path = "$.scenarios[*] ? (@.id == $id)"

    variables = func.jsonb_build_object(
        "id", stats.c.scenario_id
    )

    title = func.jsonb_path_query_first(
        Publication.config,
        cast(path + ".name", JSONPATH),
        variables,
    )

    in_draft = func.jsonb_path_exists(
        ProjectDraft.data,
        cast(path, JSONPATH),
        variables,
    )

    query = (
        select(
            stats,
            title.label("title"),
            in_draft.label("in_draft"),
        )
        .outerjoin(
            Publication,
            (Publication.site_id == stats.c.site_id)
            & (Publication.version == stats.c.version),
        )
        .outerjoin(
            ProjectDraft,
            ProjectDraft.site_id == stats.c.site_id,
        )
        .order_by(
            stats.c.started.desc(),
            stats.c.site_id,
            stats.c.scenario_id,
        )
    )

    scenarios = [
        ScenarioStats(
            site_id=row.site_id,
            scenario_id=row.scenario_id,
            name=row.title or row.scenario_id,
            is_deleted=row.in_draft is False,
            started_runs=row.started,
            completed_runs=row.completed,
            skipped_runs=row.skipped,
            completion_rate=row.completed / row.started,
        )
        for row in db.execute(query)
    ]

    started = sum(item.started_runs for item in scenarios)
    completed = sum(item.completed_runs for item in scenarios)
    skipped = sum(item.skipped_runs for item in scenarios)

    return AnalyticsSummary(
        period_from=filters.date_from,
        period_to=filters.date_to,
        started_runs=started,
        completed_runs=completed,
        skipped_runs=skipped,
        completion_rate=completed / started if started else None,
        scenarios=scenarios,
    )

def build_timeseries(
    db: Session,
    filters: AnalyticsFilters,
) -> Timeseries:
    runs = run_outcomes(filters)

    day = cast(
        func.timezone("UTC", runs.c.started_at),
        Date,
    ).label("day")

    query = select(day, *metrics(runs)).group_by(day)

    rows = {
        row.day: row
        for row in db.execute(query)
    }

    points = []
    current = filters.date_from

    while current < filters.date_to:
        row = rows.get(current)

        points.append(
            TimeseriesPoint(
                day=current,
                started_runs=row.started if row else 0,
                completed_runs=row.completed if row else 0,
                skipped_runs=row.skipped if row else 0,
            )
        )

        current += timedelta(days=1)

    return Timeseries(points=points)

def build_funnel(db: Session, filters: FunnelFilters) -> Funnel:
    config = db.scalar(
        select(Publication.config).where(
            Publication.site_id == filters.site_id,
            Publication.version == filters.config_version,
        )
    )

    if config is None:
        raise api_error(404, "VERSION_NOT_FOUND", "Такой версии нет")

    scenario = next(
        (s for s in config["scenarios"] if s["id"] == filters.scenario_id),
        None,
    )

    if scenario is None:
        raise api_error(404, "SCENARIO_NOT_FOUND", "В этой версии нет такого тура")

    events = (
        select_run_events(filters)
        .where(Event.name.in_(["tour_started", "step_shown", "step_completed"]))
        .subquery()
    )

    target = case((events.c.name != "tour_started", events.c.step_id))

    query = select(
        events.c.name,
        target,
        func.count(events.c.run_id.distinct()),
    ).group_by(events.c.name, target)

    counts = {
        (name, step_id): total
        for name, step_id, total in db.execute(query)
    }

    started = counts.get(("tour_started", None), 0)
    steps = []

    for number, step in enumerate(scenario["steps"], start=1):
        step_id = step["id"]
        shown = counts.get(("step_shown", step_id), 0)
        completed = counts.get(("step_completed", step_id), 0)

        steps.append(
            FunnelStep(
                step_id=step_id,
                title=step.get("title") or f"Шаг {number}",
                shown_runs=shown,
                completed_runs=completed,
                shown_rate=shown / started if started else None,
            )
        )

    return Funnel(
        site_id=filters.site_id,
        scenario_id=filters.scenario_id,
        scenario_name=scenario["name"],
        config_version=filters.config_version,
        started_runs=started,
        steps=steps,
    )