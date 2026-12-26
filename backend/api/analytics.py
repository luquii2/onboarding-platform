from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from api.deps import CurrentUser, DbSession, get_owned_site
from api.errors import api_error
from api.stubs import EXAMPLE_SITE_ID
from schemas.analytics import (
    AnalyticsFilters,
    AnalyticsSummary,
    Device,
    Funnel,
    FunnelFilters,
    FunnelStep,
    ScenarioStats,
    Timeseries,
    TimeseriesPoint,
)


router = APIRouter(prefix="/analytics", tags=["Аналитика"])


def get_period(
    date_from: Annotated[
        date | None, Query(alias="from", description="С этой даты, UTC")
    ] = None,
    date_to: Annotated[
        date | None, Query(alias="to", description="До этой даты, не включая, UTC")
    ] = None,
) -> tuple[date, date]:
    if date_to is None:
        date_to = datetime.now(timezone.utc).date() + timedelta(days=1)

    if date_from is None:
        if date_to < date.min + timedelta(days=7):
            raise api_error(
                422, "INVALID_PERIOD", "Слишком ранняя дата окончания периода"
            )

        date_from = date_to - timedelta(days=7)

    if date_from >= date_to:
        raise api_error(
            422, "INVALID_PERIOD", "Дата from должна быть раньше даты to"
        )

    if (date_to - date_from).days > 366:
        raise api_error(
            422, "INVALID_PERIOD", "Выберите период не длиннее 366 дней"
        )

    return date_from, date_to


Period = Annotated[tuple[date, date], Depends(get_period)]

site_query = Query(
    alias="siteId", min_length=1, max_length=100, pattern=r"\S"
)

scenario_query = Query(
    alias="scenarioId", min_length=1, max_length=100, pattern=r"\S"
)


def get_filters(
    user: CurrentUser,
    db: DbSession,
    period: Period,
    site_id: Annotated[str | None, site_query] = None,
    scenario_id: Annotated[str | None, scenario_query] = None,
    device: Device | None = None,
) -> AnalyticsFilters:
    if site_id is not None:
        get_owned_site(site_id, user, db)

    return AnalyticsFilters(
        owner_id=user.id,
        date_from=period[0],
        date_to=period[1],
        site_id=site_id,
        scenario_id=scenario_id,
        device=device,
    )


def get_funnel_filters(
    user: CurrentUser,
    db: DbSession,
    period: Period,
    site_id: Annotated[str, site_query],
    scenario_id: Annotated[str, scenario_query],
    config_version: Annotated[
        int, Query(alias="configVersion", ge=1, le=2147483647)
    ],
    device: Device | None = None,
) -> FunnelFilters:
    get_owned_site(site_id, user, db)

    return FunnelFilters(
        owner_id=user.id,
        date_from=period[0],
        date_to=period[1],
        site_id=site_id,
        scenario_id=scenario_id,
        config_version=config_version,
        device=device,
    )


Filters = Annotated[AnalyticsFilters, Depends(get_filters)]
FunnelParams = Annotated[FunnelFilters, Depends(get_funnel_filters)]


@router.get(
    "/summary",
    summary="Сводка: запуски, пропуски, дошли до конца",
)
def summary(filters: Filters) -> AnalyticsSummary:
    return AnalyticsSummary(
        period_from=filters.date_from,
        period_to=filters.date_to,
        started_runs=1240,
        skipped_runs=310,
        completed_runs=720,
        completion_rate=0.58,
        scenarios=[
            ScenarioStats(
                site_id=EXAMPLE_SITE_ID,
                scenario_id="school-intro",
                name="Знакомство со школой",
                started_runs=1240,
                skipped_runs=310,
                completed_runs=720,
                completion_rate=0.58,
            )
        ],
    )


@router.get("/timeseries", summary="Данные для графика по дням")
def timeseries(filters: Filters) -> Timeseries:
    points = []
    day = filters.date_from

    while day < filters.date_to:
        points.append(
            TimeseriesPoint(
                day=day,
                started_runs=170,
                skipped_runs=40,
                completed_runs=100,
            )
        )
        day += timedelta(days=1)

    return Timeseries(points=points)


@router.get("/funnel", summary="Воронка по шагам сценария")
def funnel(filters: FunnelParams) -> Funnel:
    return Funnel(
        site_id=filters.site_id,
        scenario_id=filters.scenario_id,
        config_version=filters.config_version,
        steps=[
            FunnelStep(
                step_id="step-1",
                title="Шаг 1",
                shown_runs=1240,
                completed_runs=960,
            ),
            FunnelStep(
                step_id="step-2",
                title="Шаг 2",
                shown_runs=960,
                completed_runs=760,
            ),
            FunnelStep(
                step_id="step-3",
                title="Шаг 3",
                shown_runs=760,
                completed_runs=720,
            ),
        ],
    )