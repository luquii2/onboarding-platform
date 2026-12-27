from fastapi import APIRouter, status
from sqlalchemy import func, select, update

from api.deps import DbSession, OwnedSite
from api.errors import api_error
from models import ProjectDraft, Publication, Site
from schemas.project import Project, ProjectResponse, ProjectSaveRequest
from services.publishing import (
    MAX_PROJECT_BYTES,
    compact_step_defaults,
    foreign_pages,
    project_size,
)

router = APIRouter(prefix="/sites", tags=["Конструктор"])


# ревизия черновика, из которой сделана текущая публикация сайта
def published_revision(site: Site, db: DbSession) -> int | None:
    return db.scalar(
        select(Publication.project_revision).where(
            Publication.site_id == site.id, Publication.version == site.published_version
        )
    )


@router.get("/{site_id}/project", summary="Получить черновик проекта")
def get_project(site: OwnedSite, db: DbSession) -> ProjectResponse:
    draft = site.draft
    return ProjectResponse(
        revision=draft.revision,
        updated_at=draft.updated_at,
        published_project_revision=published_revision(site, db),
        project=Project.model_validate(draft.data),
    )


def check_step_limits(body: ProjectSaveRequest, site: Site) -> None:
    previous = None

    for scenario in body.project.scenarios:
        for step in scenario.steps:
            for field, limit in (("title", 60), ("text", 200)):
                value = getattr(step, field)

                if len(value.encode("utf-16-le")) // 2 <= limit:
                    continue

                if previous is None:
                    draft = site.draft

                    if draft.revision != body.base_revision:
                        raise api_error(
                            409,
                            "REVISION_CONFLICT",
                            "Загрузите актуальную версию проекта.",
                            currentRevision=draft.revision,
                        )

                    previous = {
                        (s["id"], item["id"]): item
                        for s in draft.data.get("scenarios", [])
                        for item in s.get("steps", [])
                    }

                old = previous.get((scenario.id, step.id), {})

                if old.get(field) != value:
                    label = "Заголовок" if field == "title" else "Текст"

                    raise api_error(
                        422,
                        "STEP_FIELD_TOO_LONG",
                        f"{label} шага не должен превышать {limit} символов.",
                        scenarioId=scenario.id,
                        stepId=step.id,
                        field=field,
                        limit=limit,
                    )

@router.put("/{site_id}/project", summary="Сохранить черновик проекта")
def save_project(body: ProjectSaveRequest, site: OwnedSite, db: DbSession) -> ProjectResponse:
    # siteId внутри проекта всегда совпадает с сайтом из адреса
    project = body.project.model_copy(update={"site_id": site.id})

    outside = foreign_pages(project, site)
    if outside:
        raise api_error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "PAGE_OUTSIDE_SITE",
            f"Страница {outside[0]} не относится к сайту {site.base_url}",
            urls=outside,
        )

        check_step_limits(body, site)

    data = project.model_dump(mode="json", exclude_none=True)

    size = project_size(data)

    if size > MAX_PROJECT_BYTES:
        compact_step_defaults(data)
        size = project_size(data)

    if size > MAX_PROJECT_BYTES:
        raise api_error(
            status.HTTP_413_CONTENT_TOO_LARGE,
            "PROJECT_TOO_LARGE",
            "Проект больше 500 КБ. Сократите содержимое сценариев.",
        )

    # сохраняем, только если ревизия в базе всё ещё та, от которой начинала панель
    saved = db.execute(
        update(ProjectDraft)
        .where(ProjectDraft.site_id == site.id, ProjectDraft.revision == body.base_revision)
        .values(data=data, revision=ProjectDraft.revision + 1, updated_at=func.now())
        .returning(ProjectDraft.revision, ProjectDraft.updated_at)
        .execution_options(synchronize_session=False)
    ).one_or_none()

    if saved is None:
        db.rollback()
        current = db.scalar(select(ProjectDraft.revision).where(ProjectDraft.site_id == site.id))
        raise api_error(
            status.HTTP_409_CONFLICT,
            "REVISION_CONFLICT",
            "Проект изменён в другой вкладке. Загрузите актуальную версию.",
            currentRevision=current,
        )

    db.commit()
    return ProjectResponse(
        revision=saved.revision,
        updated_at=saved.updated_at,
        published_project_revision=published_revision(site, db),
        project=Project.model_validate(data),
    )