import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from ticketing.database import Database
from ticketing.errors import ConflictError, ValidationError
from ticketing.models.entities import User
from ticketing.models.enums import (
    AccountStatus,
    EventStatus,
    RegistrationStatus,
    Role,
    SessionStatus,
)
from ticketing.repositories.users import UserRepository
from ticketing.services.check_in import CheckInService
from ticketing.services.events import (
    EventInput,
    EventService,
    SessionInput,
    TicketTypeInput,
)
from ticketing.services.registrations import RegistrationService
from ticketing.services.statistics import StatisticsService

NOW = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)


@pytest.fixture
def services(database: Database) -> SimpleNamespace:
    current_time = [NOW]
    return SimpleNamespace(
        database=database,
        current_time=current_time,
        events=EventService(database, lambda: current_time[0]),
        registrations=RegistrationService(database, lambda: current_time[0]),
        check_in=CheckInService(database, lambda: current_time[0]),
        statistics=StatisticsService(database),
    )


def create_user(
    database: Database,
    suffix: str,
    roles: tuple[Role, ...],
) -> User:
    return UserRepository(database).create(
        User(
            student_id=f"student-{suffix}",
            username=f"user-{suffix}",
            password_hash="hash",
            name=f"User {suffix}",
            account_status=AccountStatus.ACTIVE,
            created_at=NOW,
            roles=roles,
        )
    )


def multi_session_input(
    services: SimpleNamespace, *, same_time: bool = False
) -> EventInput:
    category = services.events.categories.list_all()[0]
    morning_start = NOW + timedelta(days=2, hours=2)
    evening_start = morning_start if same_time else NOW + timedelta(days=2, hours=10)
    morning = SessionInput(
        name="上午场",
        start_time=morning_start,
        end_time=morning_start + timedelta(hours=2),
        location="主会场",
        registration_deadline=NOW + timedelta(days=1),
        ticket_types=(TicketTypeInput("普通票", 1),),
    )
    evening = SessionInput(
        name="晚场",
        start_time=evening_start,
        end_time=evening_start + timedelta(hours=2),
        location="分会场",
        registration_deadline=NOW + timedelta(days=2),
        ticket_types=(TicketTypeInput("普通票", 2),),
    )
    return EventInput(
        category_id=category.category_id,
        title="多场次活动",
        start_time=morning.start_time,
        end_time=evening.end_time,
        location=morning.location,
        registration_deadline=morning.registration_deadline,
        description="两个独立场次",
        contact="events@example.com",
        ticket_types=(),
        sessions=(morning, evening),
    )


def publish_multi_session_event(
    services: SimpleNamespace,
    *,
    same_time: bool = False,
) -> SimpleNamespace:
    from ticketing.models.entities import Category
    from ticketing.repositories.events import CategoryRepository

    if not services.events.categories.list_all():
        CategoryRepository(services.database).create(
            Category(name="Lecture", enabled=True)
        )
    organizer = create_user(services.database, "organizer", (Role.ORGANIZER,))
    admin = create_user(services.database, "admin", (Role.ADMIN,))
    event = services.events.create_event(
        organizer.user_id,
        multi_session_input(services, same_time=same_time),
    )
    services.events.submit_for_review(organizer.user_id, event.event_id)
    event = services.events.review_event(
        admin.user_id,
        event.event_id,
        approve=True,
        comment="Approved",
    )
    sessions = services.events.list_sessions(event.event_id)
    return SimpleNamespace(
        organizer=organizer,
        admin=admin,
        event=event,
        morning=sessions[0],
        evening=sessions[1],
    )


def test_user_can_register_different_sessions_with_independent_deadlines(
    services: SimpleNamespace,
    tmp_path: Path,
) -> None:
    fixture = publish_multi_session_event(services)
    participant = create_user(services.database, "participant", (Role.PARTICIPANT,))
    other = create_user(services.database, "other", (Role.PARTICIPANT,))
    morning_ticket = services.events.list_ticket_types_for_session(
        fixture.morning.session_id
    )[0]
    evening_ticket = services.events.list_ticket_types_for_session(
        fixture.evening.session_id
    )[0]

    morning = services.registrations.register(
        participant.user_id,
        morning_ticket.ticket_type_id,
    )
    evening = services.registrations.register(
        participant.user_id,
        evening_ticket.ticket_type_id,
    )

    assert morning.session_id == fixture.morning.session_id
    assert evening.session_id == fixture.evening.session_id
    with pytest.raises(ConflictError, match="该场次"):
        services.registrations.register(
            participant.user_id,
            morning_ticket.ticket_type_id,
        )

    services.current_time[0] = fixture.morning.registration_deadline
    late_other = services.registrations.register(
        other.user_id,
        evening_ticket.ticket_type_id,
    )
    assert late_other.status is RegistrationStatus.CONFIRMED
    with pytest.raises(ConflictError, match="已截止"):
        services.registrations.register(other.user_id, morning_ticket.ticket_type_id)

    statistics = services.statistics.event_statistics(
        fixture.organizer.user_id,
        fixture.event.event_id,
    )
    assert [session.name for session in statistics.sessions] == ["上午场", "晚场"]
    output = services.statistics.export_event_registrations(
        fixture.organizer.user_id,
        fixture.event.event_id,
        tmp_path / "sessions.csv",
    )
    with output.open(encoding="utf-8", newline="") as exported:
        rows = list(csv.reader(exported))
    assert rows[0][3] == "场次"
    assert {row[3] for row in rows[1:]} == {"上午场", "晚场"}


def test_cancel_one_session_only_affects_its_registrations(
    services: SimpleNamespace,
) -> None:
    fixture = publish_multi_session_event(services)
    morning_user = create_user(services.database, "morning", (Role.PARTICIPANT,))
    evening_user = create_user(services.database, "evening", (Role.PARTICIPANT,))
    morning_ticket = services.events.list_ticket_types_for_session(
        fixture.morning.session_id
    )[0]
    evening_ticket = services.events.list_ticket_types_for_session(
        fixture.evening.session_id
    )[0]
    morning = services.registrations.register(
        morning_user.user_id,
        morning_ticket.ticket_type_id,
    )
    evening = services.registrations.register(
        evening_user.user_id,
        evening_ticket.ticket_type_id,
    )

    services.events.cancel_session(
        fixture.organizer.user_id,
        fixture.evening.session_id,
        "场地不可用",
    )

    assert (
        services.registrations.registrations.get_by_id(evening.registration_id).status
        is RegistrationStatus.CANCELLED
    )
    assert (
        services.registrations.registrations.get_by_id(morning.registration_id).status
        is RegistrationStatus.CONFIRMED
    )
    assert services.events.get_event(fixture.event.event_id).status is (
        EventStatus.PUBLISHED
    )
    notifications = services.events.notifications.list_for_user(evening_user.user_id)
    assert "晚场" in notifications[0].content

    services.events.cancel_session(
        fixture.organizer.user_id,
        fixture.morning.session_id,
        "活动整体调整",
    )
    assert services.events.get_event(fixture.event.event_id).status is (
        EventStatus.CANCELLED
    )


def test_dynamic_code_cannot_be_redeemed_for_another_session(
    services: SimpleNamespace,
) -> None:
    fixture = publish_multi_session_event(services, same_time=True)
    participant = create_user(services.database, "participant", (Role.PARTICIPANT,))
    staff = create_user(services.database, "staff", (Role.PARTICIPANT,))
    morning_ticket = services.events.list_ticket_types_for_session(
        fixture.morning.session_id
    )[0]
    registration = services.registrations.register(
        participant.user_id,
        morning_ticket.ticket_type_id,
    )
    services.events.assign_staff(
        fixture.organizer.user_id,
        fixture.event.event_id,
        staff.user_id,
    )
    services.current_time[0] = fixture.morning.start_time - timedelta(minutes=30)
    dynamic = services.check_in.generate_dynamic_code(
        participant.user_id,
        registration.registration_id,
    )

    with pytest.raises(ValidationError, match="不属于当前场次"):
        services.check_in.redeem(
            staff.user_id,
            fixture.evening.session_id,
            dynamic.code,
        )
    checked_in = services.check_in.redeem(
        staff.user_id,
        fixture.morning.session_id,
        dynamic.code,
    )
    assert checked_in.status is RegistrationStatus.CHECKED_IN
    assigned = services.check_in.list_assigned_sessions(staff.user_id)
    assert {session.session_id for session in assigned} == {
        fixture.morning.session_id,
        fixture.evening.session_id,
    }


def test_event_ends_only_after_all_sessions_end(
    services: SimpleNamespace,
) -> None:
    fixture = publish_multi_session_event(services)
    participant = create_user(services.database, "participant", (Role.PARTICIPANT,))
    morning_ticket = services.events.list_ticket_types_for_session(
        fixture.morning.session_id
    )[0]
    evening_ticket = services.events.list_ticket_types_for_session(
        fixture.evening.session_id
    )[0]
    morning = services.registrations.register(
        participant.user_id,
        morning_ticket.ticket_type_id,
    )
    evening = services.registrations.register(
        participant.user_id,
        evening_ticket.ticket_type_id,
    )

    services.current_time[0] = fixture.morning.end_time + timedelta(seconds=1)
    assert services.events.end_due_events() == []
    assert services.events.get_session(fixture.morning.session_id).status is (
        SessionStatus.ENDED
    )
    assert services.events.get_event(fixture.event.event_id).status is (
        EventStatus.PUBLISHED
    )
    assert (
        services.registrations.registrations.get_by_id(morning.registration_id).status
        is RegistrationStatus.ABSENT
    )
    assert (
        services.registrations.registrations.get_by_id(evening.registration_id).status
        is RegistrationStatus.CONFIRMED
    )

    services.current_time[0] = fixture.evening.end_time + timedelta(seconds=1)
    ended = services.events.end_due_events()
    assert [event.event_id for event in ended] == [fixture.event.event_id]
    assert services.events.get_event(fixture.event.event_id).status is EventStatus.ENDED
    assert (
        services.registrations.registrations.get_by_id(evening.registration_id).status
        is RegistrationStatus.ABSENT
    )
