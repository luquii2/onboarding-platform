from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.analytics import get_filters, get_funnel_filters, get_period
from core.security import create_access_token
from db import Base, engine, get_db
from main import app
from models import Event, ProjectDraft, Publication, Site, User
from services.analytics import select_run_events, select_runs


URL = "/api/v1/analytics/"
REPORTS = ["summary", "timeseries", "funnel"]

FUNNEL = {
    "siteId": "school",
    "scenarioId": "intro",
    "configVersion": 1,
}

DATES = {
    "from": "2026-12-01",
    "to": "2026-12-08",
}


@pytest.fixture
def db():
    with engine.connect() as conn, conn.begin() as transaction:
        schema = "test_analytics_" + uuid4().hex

        conn.execute(text(f"CREATE SCHEMA {schema}"))
        conn.execute(text(f"SET LOCAL search_path TO {schema}"))

        Base.metadata.create_all(conn)

        with Session(
            bind=conn,
            join_transaction_mode="create_savepoint",
        ) as session:
            for uid in (1, 2, 3):
                session.add(
                    User(
                        id=uid,
                        company_name="Test",
                        email=f"user{uid}@example.org",
                        password_hash="unused",
                        terms_accepted_at=datetime.now(timezone.utc),
                    )
                )

            for site_id, uid in [
                ("school", 1),
                ("shop", 1),
                ("other", 2),
            ]:
                origin = f"https://{site_id}.example.org"

                session.add(
                    Site(
                        id=site_id,
                        name=site_id,
                        owner_id=uid,
                        base_url=origin,
                        origin=origin,
                    )
                )

            session.flush()

            yield session

        transaction.rollback()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db

    try:
        with TestClient(app) as client:
            client.headers["Authorization"] = (
                "Bearer " + create_access_token(1, 0)
            )

            yield client

    finally:
        del app.dependency_overrides[get_db]


def test_openapi():
    for report in REPORTS:
        params = app.openapi()["paths"][URL + report]["get"]["parameters"]

        required = set(FUNNEL) if report == "funnel" else set()

        assert {p["name"] for p in params} == {
            "siteId",
            "scenarioId",
            "from",
            "to",
            "device",
        } | required

        assert {
            p["name"] for p in params if p["required"]
        } == required


def test_default_period():
    today = datetime.now(timezone.utc).date()

    assert get_period() == (
        today - timedelta(days=6),
        today + timedelta(days=1),
    )

    assert get_period(date_to=date(2026, 12, 8)) == (
        date(2026, 12, 1),
        date(2026, 12, 8),
    )


@pytest.mark.parametrize("report", REPORTS)
def test_permissions_and_filters(client, report, published):
    params = {
        **DATES,
        "device": "mobile",
        "siteId": "school",
        "scenarioId": "intro",
    }

    if report == "funnel":
        params.update(FUNNEL)

    assert client.get(URL + report, params=params).status_code == 200

    for site_id in ("other", "missing"):
        response = client.get(
            URL + report,
            params={**params, "siteId": site_id, "ownerId": 2},
        )

        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "SITE_NOT_FOUND"

    for extra in (
        {"device": "tablet"},
        {"from": DATES["to"]},
        {"siteId": ""},
        {"scenarioId": "  "},
    ):
        assert client.get(
            URL + report, params=params | extra
        ).status_code == 422

    del client.headers["Authorization"]

    assert client.get(URL + report, params=params).status_code == 401


def test_dates(client):
    response = client.get(URL + "summary", params=DATES)

    assert response.json()["periodFrom"] == DATES["from"]
    assert response.json()["periodTo"] == DATES["to"]

    response = client.get(URL + "timeseries", params=DATES)

    assert [point["day"] for point in response.json()["points"]] == [
        f"2026-12-0{day}" for day in range(1, 8)
    ]

    for params in [
        {"from": "2026-12-09", "to": "2026-12-08"},
        {"from": "2025-01-01", "to": "2026-01-03"},
        {"to": "0001-01-01"},
    ]:
        response = client.get(URL + "summary", params=params)

        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "INVALID_PERIOD"


def test_required_funnel_params(client):
    for key in FUNNEL:
        params = FUNNEL.copy()
        del params[key]

        assert client.get(
            URL + "funnel", params=params
        ).status_code == 422

    assert client.get(
        URL + "funnel",
        params=FUNNEL | {"configVersion": 0},
    ).status_code == 422


def test_filtered_starts(db):
    period = (date(2026, 12, 1), date(2026, 12, 8))

    def add(
        site,
        run,
        ts,
        device="mobile",
        scenario="intro",
        version=1,
        name="tour_started",
    ):
        db.add(
            Event(
                site_id=site,
                run_id=run,
                event_id=uuid4().hex,
                name=name,
                device=device,
                scenario_id=scenario,
                config_version=version,
                occurred_at=datetime.fromisoformat(ts),
            )
        )

    add("school", "a", "2026-12-01T00:00:00Z")
    add("school", "a", "2026-12-02T00:00:00Z", "desktop")
    add("shop", "a", "2026-12-07T23:59:59Z")
    add("other", "a", "2026-12-02T00:00:00Z")
    add("school", "b", "2026-12-08T00:00:00Z")
    add("school", "c", "2026-12-01T04:59:59+05:00")
    add("school", "c", "2026-12-01T00:01:00Z")
    add("school", "d", "2026-12-01T12:00:00Z", "desktop", "checkout")
    add("school", "e", "2026-12-02T12:00:00Z", version=2)
    add("school", "f", "2026-12-02T13:00:00Z", name="tour_completed")

    db.flush()

    user = db.get(User, 1)

    def keys(filters):
        return sorted(
            (r.site_id, r.run_id)
            for r in db.execute(select_runs(filters))
        )

    assert keys(get_filters(user, db, period)) == [
        ("school", "a"),
        ("school", "d"),
        ("school", "e"),
        ("shop", "a"),
    ]

    assert keys(
        get_filters(user, db, period, site_id="shop")
    ) == [("shop", "a")]

    assert keys(
        get_filters(user, db, period, scenario_id="checkout")
    ) == [("school", "d")]

    assert keys(
        get_filters(user, db, period, device="desktop")
    ) == [("school", "d")]

    assert keys(
        get_funnel_filters(user, db, period, "school", "intro", 1, "mobile")
    ) == [("school", "a")]

    assert keys(get_filters(db.get(User, 3), db, period)) == []


def test_completion_after_midnight(db):
    for site, scenario, version, name, ts, device in [
        ("school", "intro", 1, "tour_started", "2026-12-07T23:59:55Z", "mobile"),
        ("school", "intro", 1, "tour_completed", "2026-12-08T00:00:03Z", "desktop"),
        ("other", "intro", 1, "tour_skipped", "2026-12-08T00:00:05Z", "mobile"),
        ("school", "intro", 2, "step_shown", "2026-12-08T00:00:06Z", "mobile"),
        ("school", "extra", 1, "step_shown", "2026-12-08T00:00:06Z", "mobile"),
    ]:
        db.add(
            Event(
                site_id=site,
                scenario_id=scenario,
                config_version=version,
                run_id="a",
                event_id=uuid4().hex,
                name=name,
                device=device,
                occurred_at=datetime.fromisoformat(ts),
            )
        )

    db.flush()

    user = db.get(User, 1)

    period = (date(2026, 12, 7), date(2026, 12, 8))

    filters = get_filters(user, db, period, device="mobile")

    rows = db.execute(
        select_run_events(filters).order_by(Event.occurred_at)
    ).all()

    assert [event.name for event, start in rows] == [
        "tour_started",
        "tour_completed",
    ]

    assert rows[1].started_at == datetime.fromisoformat(
        "2026-12-07T23:59:55Z"
    )

    next_day = (date(2026, 12, 8), date(2026, 12, 9))

    assert db.execute(
        select_run_events(get_filters(user, db, next_day))
    ).all() == []

def add_event(
    db,
    run,
    name,
    ts,
    site="school",
    version=1,
    device="mobile",
    step_id=None,
):
    db.add(
        Event(
            site_id=site,
            scenario_id="intro",
            config_version=version,
            run_id=run,
            event_id=uuid4().hex,
            name=name,
            step_id=step_id,
            device=device,
            occurred_at=datetime.fromisoformat(ts),
        )
    )

def test_empty_reports(client):
    summary = client.get(
        URL + "summary", params=DATES
    ).json()

    assert summary["startedRuns"] == 0
    assert summary["completionRate"] is None
    assert summary["scenarios"] == []

    points = client.get(
        URL + "timeseries", params=DATES
    ).json()["points"]

    assert len(points) == 7
    assert all(p["startedRuns"] == 0 for p in points)


def test_reports(client, db):
    db.execute(
        text("SET LOCAL TIME ZONE 'Asia/Yekaterinburg'")
    )

    for version, name in [
        (1, "Старый тур"),
        (2, "Новый тур"),
    ]:
        db.add(
            Publication(
                site_id="school",
                version=version,
                config={
                    "scenarios": [
                        {"id": "intro", "name": name}
                    ]
                },
            )
        )

    db.add(
        ProjectDraft(
            site_id="school",
            data={"scenarios": []},
        )
    )

    start = "2026-12-07T23:59:55Z"

    add_event(db, "a", "tour_started", start)
    add_event(db, "a", "tour_started", start)

    add_event(
        db, "a", "tour_completed", "2026-12-08T00:00:02Z"
    )

    add_event(
        db, "a", "tour_skipped", "2026-12-08T00:00:03Z"
    )

    add_event(db, "b", "tour_started", start, version=2)
    add_event(db, "b", "tour_skipped", start, version=2)
    add_event(db, "c", "tour_started", start, device="desktop")
    add_event(db, "c", "tour_error", start, device="desktop")
    add_event(db, "x", "tour_started", start, site="other")

    db.flush()

    summary = client.get(
        URL + "summary", params=DATES
    ).json()

    assert summary["startedRuns"] == 3
    assert summary["completedRuns"] == 1
    assert summary["skippedRuns"] == 1
    assert summary["completionRate"] == pytest.approx(1 / 3)
    assert summary["scenarios"][0]["name"] == "Новый тур"
    assert summary["scenarios"][0]["isDeleted"] is True

    points = client.get(
        URL + "timeseries", params=DATES
    ).json()["points"]

    assert points[-1] == {
        "day": "2026-12-07",
        "startedRuns": 3,
        "completedRuns": 1,
        "skippedRuns": 1,
    }

    params = DATES | {"device": "desktop"}

    assert client.get(
        URL + "summary", params=params
    ).json()["completionRate"] == 0


def test_site_cards(client, db):
    today = datetime.now(timezone.utc).date()

    for days in (0, 6, 7):
        ts = (
            today - timedelta(days=days)
        ).isoformat() + "T00:00:00Z"

        add_event(db, str(days), "tour_started", ts)

    db.flush()

    card = client.get("/api/v1/sites/school").json()

    summary = client.get(
        URL + "summary",
        params={"siteId": "school"},
    ).json()

    assert card["startsLast7Days"] == summary["startedRuns"] == 2


def test_two_sites(client, db):
    for site in ("school", "shop"):
        db.add(
            Publication(
                site_id=site,
                version=1,
                config={
                    "scenarios": [
                        {"id": "intro", "name": site}
                    ]
                },
            )
        )

        db.add(
            ProjectDraft(
                site_id=site,
                data={
                    "scenarios": [
                        {"id": "intro", "enabled": False}
                    ]
                },
            )
        )

        add_event(
            db, "a", "tour_started",
            "2026-12-01T10:00:00Z", site,
        )

    add_event(
        db, "a", "tour_completed",
        "2026-12-01T10:00:01Z",
    )

    add_event(
        db, "b", "tour_started",
        "2026-12-01T10:00:02Z", "shop",
    )

    db.flush()

    summary = client.get(
        URL + "summary", params=DATES
    ).json()

    assert summary["completionRate"] == pytest.approx(1 / 3)

    tours = {
        row["siteId"]: row
        for row in summary["scenarios"]
    }

    assert tours["school"]["completionRate"] == 1
    assert tours["shop"]["completionRate"] == 0
    assert tours["shop"]["isDeleted"] is False

@pytest.fixture
def published(db):
    scenario = {
        "id": "intro",
        "name": "Знакомство",
        "steps": [
            {"id": "b", "title": "Профиль"},
            {"id": "a", "title": "Настройки"},
        ],
    }

    db.add(Publication(
        site_id="school",
        version=1,
        config={"scenarios": [scenario]},
    ))

    db.flush()


def test_funnel_counts(client, db, published):
    start = "2026-12-07T23:59:55Z"
    end = "2026-12-08T00:00:02Z"

    for run in ("r1", "r2", "r3"):
        add_event(db, run, "tour_started", start, step_id="b")

    for run in ("r1", "r2", "r1"):
        add_event(db, run, "step_shown", start, step_id="b")

    for _ in range(2):
        add_event(db, "r1", "step_completed", end, step_id="b")

    add_event(db, "r1", "step_shown", end, step_id="a")
    add_event(db, "other", "step_shown", start, step_id="a")
    db.flush()

    data = client.get(
        URL + "funnel", params=DATES | FUNNEL
    ).json()

    assert data["startedRuns"] == 3
    assert data["scenarioName"] == "Знакомство"

    first, last = data["steps"]

    assert first["stepId"] == "b"
    assert first["shownRuns"] == 2
    assert first["completedRuns"] == 1
    assert first["shownRate"] == pytest.approx(2 / 3)

    assert last["stepId"] == "a"
    assert last["shownRuns"] == 1
    assert last["completedRuns"] == 0


def test_funnel_version(client, db, published):
    db.add(ProjectDraft(
        site_id="school",
        data={"scenarios": []},
    ))

    ts = "2026-12-02T10:00:00Z"

    for version, device in [
        (1, "mobile"),
        (1, "desktop"),
        (2, "mobile"),
    ]:
        run = f"{version}-{device}"

        add_event(
            db, run, "tour_started", ts,
            version=version, device=device,
        )

        add_event(
            db, run, "step_shown", ts,
            version=version, step_id="b",
        )

    db.flush()

    params = DATES | FUNNEL | {"device": "mobile"}

    data = client.get(
        URL + "funnel", params=params
    ).json()

    assert data["startedRuns"] == 1
    assert data["steps"][0]["title"] == "Профиль"
    assert data["steps"][0]["shownRuns"] == 1
    assert data["steps"][1]["shownRate"] == 0


def test_funnel_empty(client, published):
    data = client.get(
        URL + "funnel", params=DATES | FUNNEL
    ).json()

    assert data["startedRuns"] == 0
    assert len(data["steps"]) == 2

    for step in data["steps"]:
        assert step["shownRuns"] == step["completedRuns"] == 0
        assert step["shownRate"] is None


def test_funnel_missing(client, published):
    for extra, code in [
        ({"configVersion": 99}, "VERSION_NOT_FOUND"),
        ({"scenarioId": "missing"}, "SCENARIO_NOT_FOUND"),
    ]:
        response = client.get(
            URL + "funnel",
            params=DATES | FUNNEL | extra,
        )

        assert response.status_code == 404
        assert response.json()["detail"]["code"] == code