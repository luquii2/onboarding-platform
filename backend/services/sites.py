from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.config import settings
from models import ProjectDraft, Site
from schemas.analytics import AnalyticsFilters
from schemas.site import InstallationStatus, SiteResponse
from services.analytics import select_runs


def installation_status(site: Site) -> InstallationStatus:
    if site.last_seen_at is None:
        return "not_detected"
    active_since = datetime.now(timezone.utc) - timedelta(hours=settings.widget_active_hours)
    return "connected" if site.last_seen_at >= active_since else "inactive"


def build_site_responses(
    db: Session,
    sites: list[Site],
) -> list[SiteResponse]:
    site_ids = [site.id for site in sites]

    if not site_ids:
        return []

    scenarios_count = dict(
        db.execute(
            select(
                ProjectDraft.site_id,
                func.jsonb_array_length(
                    ProjectDraft.data["scenarios"]
                ),
            )
            .where(ProjectDraft.site_id.in_(site_ids))
        ).all()
    )

    end = datetime.now(timezone.utc).date() + timedelta(days=1)

    filters = AnalyticsFilters(
        owner_id=sites[0].owner_id,
        date_from=end - timedelta(days=7),
        date_to=end,
    )

    runs = select_runs(filters).subquery()

    starts = dict(
        db.execute(
            select(runs.c.site_id, func.count())
            .where(runs.c.site_id.in_(site_ids))
            .group_by(runs.c.site_id)
        ).all()
    )

    return [
        SiteResponse(
            id=site.id,
            name=site.name,
            base_url=site.base_url,
            origin=site.origin,
            base_path=site.base_path,
            published_version=site.published_version,
            installation_status=installation_status(site),
            scenarios_count=scenarios_count.get(site.id, 0),
            starts_last_7_days=starts.get(site.id, 0),
            last_seen_at=site.last_seen_at,
            last_seen_page=site.last_seen_page,
            widget_version=site.widget_version,
            created_at=site.created_at,
        )
        for site in sites
    ]