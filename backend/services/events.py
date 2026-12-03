from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from core.urls import clean_page_url, page_belongs_to_site
from models import Event, Publication, Site
from schemas.public import EventBatchResponse, EventIn, RejectedEvent

# событие не старше суток и не из далёкого будущего (запас на сбитые часы)
MAX_AGE = timedelta(hours=24)
MAX_FUTURE = timedelta(minutes=5)


# {версия: {id сценария: {id шагов}}} по неизменяемым снимкам публикаций
def load_catalog(db: Session, site: Site, versions: set[int]) -> dict[int, dict[str, set[str]]]:
    rows = db.execute(
        select(Publication.version, Publication.config).where(
            Publication.site_id == site.id,
            Publication.version.in_(versions),
        )
    ).all()
    return {
        version: {
            scenario["id"]: {step["id"] for step in scenario.get("steps", [])}
            for scenario in config.get("scenarios", [])
        }
        for version, config in rows
    }


# причина отказа или None, если событие корректно
def rejection_reason(event: EventIn, catalog: dict, now: datetime) -> str | None:
    scenarios = catalog.get(event.config_version)
    if scenarios is None:
        return "UNKNOWN_VERSION"
    if event.scenario_id not in scenarios:
        return "UNKNOWN_SCENARIO"
    if event.step_id is not None and event.step_id not in scenarios[event.scenario_id]:
        return "UNKNOWN_STEP"
    if not (now - MAX_AGE <= event.occurred_at <= now + MAX_FUTURE):
        return "BAD_TIME"
    return None


# адрес страницы без ?query и #hash; чужие и некорректные адреса не храним
def safe_page_url(url: str | None, site: Site) -> str | None:
    if not url:
        return None
    try:
        cleaned = clean_page_url(url)
    except ValueError:
        return None
    return cleaned if page_belongs_to_site(cleaned, site.origin, site.base_path) else None


def store_events(db: Session, site: Site, events: list[EventIn]) -> EventBatchResponse:
    now = datetime.now(timezone.utc)
    catalog = load_catalog(db, site, {event.config_version for event in events})

    rows, rejected = [], []
    for event in events:
        reason = rejection_reason(event, catalog, now)
        if reason:
            rejected.append(RejectedEvent(event_id=event.event_id, reason=reason))
            continue
        rows.append(
            {
                "site_id": site.id,
                "event_id": event.event_id,
                "name": event.name,
                "run_id": event.run_id,
                "scenario_id": event.scenario_id,
                "config_version": event.config_version,
                "step_id": event.step_id,
                "step_index": event.step_index,
                "device": event.device,
                "page_url": safe_page_url(event.page_url, site),
                "message": event.message,
                "occurred_at": event.occurred_at,
            }
        )

    inserted = 0
    if rows:
        # повторный event_id молча пропускается; RETURNING даёт только вставленные строки
        statement = (
            insert(Event)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["site_id", "event_id"])
            .returning(Event.id)
        )
        inserted = len(db.execute(statement).all())
        db.commit()

    return EventBatchResponse(
        accepted=inserted,
        duplicates=len(rows) - inserted,
        rejected=rejected,
    )