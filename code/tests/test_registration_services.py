import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from ticketing.database import Database
from ticketing.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from ticketing.models.entities import Category, User
from ticketing.models.enums import AccountStatus, RegistrationStatus, Role
from ticketing.repositories.events import CategoryRepository, TicketTypeRepository
from ticketing.repositories.registrations import (
    CheckInTicketRepository,
    RegistrationRepository,
)
from ticketing.repositories.support import NotificationRepository
from ticketing.repositories.users import UserRepository
from ticketing.services.check_in import CheckInService
from ticketing.services.events import EventInput, EventService, TicketTypeInput
from ticketing.services.registrations import RegistrationService
from ticketing.services.statistics import StatisticsService

NOW = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)


@pytest.fixture
def core(database: Database) -> SimpleNamespace:
    current_time = [NOW]
    event_service = EventService(database, lambda: current_time[0])
    return SimpleNamespace(
        database=database,
        current_time=current_time,
        events=event_service,
        registrations=RegistrationService(database, lambda: current_time[0]),
        check_in=CheckInService(database, lambda: current_time[0]),
        statistics=StatisticsService(database),
    )


def create_user(
    database: Database,
    suffix: str,
    roles: tuple[Role, ...] = (Role.PARTICIPANT,),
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


def create_organizer(database: Database, suffix: str = "organizer") -> User:
    return create_user(
        database,
        suffix,
        (Role.PARTICIPANT, Role.ORGANIZER),
    )


def publish_event(
    core: SimpleNamespace,
    *,
    capacity: int = 2,
) -> tuple[object, object]:
    organizer = create_organizer(core.database)
    admin = create_user(core.database, "admin", (Role.ADMIN,))
    category = CategoryRepository(core.database).create(
        Category(name=f"Lecture-{organizer.user_id}", enabled=True)
    )
    data = EventInput(
        category_id=category.category_id,
        title="Python Lecture",
        start_time=NOW + timedelta(days=2),
        end_time=NOW + timedelta(days=2, hours=2),
        location="Room 101",
        registration_deadline=NOW + timedelta(days=1),
        description="Description",
        contact="organizer@example.com",
        ticket_types=(TicketTypeInput("Standard", capacity),),
    )
    event = core.events.create_event(organizer.user_id, data)
    core.events.submit_for_review(organizer.user_id, event.event_id)
    event = core.events.review_event(
        admin.user_id,
        event.event_id,
        approve=True,
        comment="Approved",
    )
    ticket = TicketTypeRepository(core.database).list_for_event(event.event_id)[0]
    return event, ticket


def test_registration_capacity_waitlist_and_duplicate(core: SimpleNamespace) -> None:
    event, ticket = publish_event(core, capacity=2)
    participants = [
        create_user(core.database, f"participant-{index}") for index in range(4)
    ]

    first = core.registrations.register(participants[0].user_id, ticket.ticket_type_id)
    second = core.registrations.register(participants[1].user_id, ticket.ticket_type_id)
    waitlisted = core.registrations.register(
        participants[2].user_id,
        ticket.ticket_type_id,
    )

    assert first.status is RegistrationStatus.CONFIRMED
    assert second.status is RegistrationStatus.CONFIRMED
    assert waitlisted.status is RegistrationStatus.WAITLISTED
    assert waitlisted.queue_position == 1
    assert (
        TicketTypeRepository(core.database)
        .get_by_id(ticket.ticket_type_id)
        .registered_count
        == 2
    )
    tickets = CheckInTicketRepository(core.database)
    assert tickets.get_by_registration_id(first.registration_id) is not None
    assert tickets.get_by_registration_id(waitlisted.registration_id) is None

    with pytest.raises(ConflictError, match="不能重复报名"):
        core.registrations.register(participants[0].user_id, ticket.ticket_type_id)
    with pytest.raises(ConflictError, match="均已满"):
        core.registrations.register(participants[3].user_id, ticket.ticket_type_id)


def test_cancel_reindexes_waitlist_and_promotes_first_user(
    core: SimpleNamespace,
) -> None:
    event, ticket = publish_event(core, capacity=4)
    participants = [
        create_user(core.database, f"participant-{index}") for index in range(6)
    ]
    confirmed = [
        core.registrations.register(participants[index].user_id, ticket.ticket_type_id)
        for index in range(4)
    ]
    first_waitlist = core.registrations.register(
        participants[4].user_id,
        ticket.ticket_type_id,
    )
    second_waitlist = core.registrations.register(
        participants[5].user_id,
        ticket.ticket_type_id,
    )

    core.registrations.cancel(participants[4].user_id, first_waitlist.registration_id)
    remaining = core.registrations.registrations.get_by_id(
        second_waitlist.registration_id
    )
    assert remaining.queue_position == 1
    assert remaining.status is RegistrationStatus.WAITLISTED

    core.registrations.cancel(participants[0].user_id, confirmed[0].registration_id)

    promoted = core.registrations.registrations.get_by_id(
        second_waitlist.registration_id
    )
    assert promoted.status is RegistrationStatus.CONFIRMED
    assert promoted.queue_position is None
    assert (
        TicketTypeRepository(core.database)
        .get_by_id(ticket.ticket_type_id)
        .registered_count
        == 4
    )
    assert (
        CheckInTicketRepository(core.database).get_by_registration_id(
            promoted.registration_id
        )
        is not None
    )
    notifications = NotificationRepository(core.database).list_for_user(
        participants[5].user_id
    )
    assert len(notifications) == 1
    assert "递补成功" in notifications[0].content

    with pytest.raises(ConflictError, match="不能取消"):
        core.registrations.cancel(participants[0].user_id, confirmed[0].registration_id)


def test_registration_rejects_conflicts_deadline_and_unpublished_event(
    core: SimpleNamespace,
) -> None:
    event, ticket = publish_event(core)
    organizer = create_organizer(core.database, "second-organizer")
    admin = create_user(core.database, "second-admin", (Role.ADMIN,))
    staff = create_user(core.database, "staff")
    participant = create_user(core.database, "participant")
    core.events.assign_staff(event.organizer_id, event.event_id, staff.user_id)

    with pytest.raises(PermissionDeniedError, match="组织者"):
        core.registrations.register(event.organizer_id, ticket.ticket_type_id)
    with pytest.raises(PermissionDeniedError, match="权限"):
        core.registrations.register(admin.user_id, ticket.ticket_type_id)
    with pytest.raises(PermissionDeniedError, match="检票人员"):
        core.registrations.register(staff.user_id, ticket.ticket_type_id)

    category = CategoryRepository(core.database).create(
        Category(name="Draft category", enabled=True)
    )
    draft = core.events.create_event(
        organizer.user_id,
        EventInput(
            category_id=category.category_id,
            title="Draft",
            start_time=NOW + timedelta(days=3),
            end_time=NOW + timedelta(days=3, hours=1),
            location="Room",
            registration_deadline=NOW + timedelta(days=2),
            description="Description",
            contact="Contact",
            ticket_types=(TicketTypeInput("Standard", 2),),
        ),
    )
    draft_ticket = TicketTypeRepository(core.database).list_for_event(draft.event_id)[0]
    with pytest.raises(ConflictError, match="尚未发布"):
        core.registrations.register(participant.user_id, draft_ticket.ticket_type_id)

    core.current_time[0] = event.registration_deadline
    with pytest.raises(ConflictError, match="已截止"):
        core.registrations.register(participant.user_id, ticket.ticket_type_id)


def test_dynamic_code_verification_permissions_and_single_redemption(
    core: SimpleNamespace,
) -> None:
    event, ticket = publish_event(core)
    participant = create_user(core.database, "participant")
    other_user = create_user(core.database, "other")
    staff = create_user(core.database, "staff")
    registration = core.registrations.register(
        participant.user_id,
        ticket.ticket_type_id,
    )
    core.events.assign_staff(event.organizer_id, event.event_id, staff.user_id)
    core.current_time[0] = event.start_time - timedelta(minutes=30)
    dynamic = core.check_in.generate_dynamic_code(
        participant.user_id,
        registration.registration_id,
    )

    assert dynamic.expires_at > core.current_time[0]
    with pytest.raises(NotFoundError, match="不属于"):
        core.check_in.generate_dynamic_code(
            other_user.user_id, registration.registration_id
        )
    with pytest.raises(PermissionDeniedError):
        core.check_in.redeem(participant.user_id, event.event_id, dynamic.code)
    with pytest.raises(ValidationError, match="无效"):
        core.check_in.redeem(staff.user_id, event.event_id, dynamic.code + "x")

    fresh_service = CheckInService(
        core.database,
        lambda: core.current_time[0],
    )
    checked_in = fresh_service.redeem(staff.user_id, event.event_id, dynamic.code)

    assert checked_in.status is RegistrationStatus.CHECKED_IN
    assert checked_in.checked_in_at == core.current_time[0]
    with pytest.raises(ConflictError, match="已核销|已签到"):
        fresh_service.redeem(staff.user_id, event.event_id, dynamic.code)


def test_dynamic_code_expires_and_check_in_has_time_window(
    core: SimpleNamespace,
) -> None:
    event, ticket = publish_event(core, capacity=3)
    first = create_user(core.database, "first")
    second = create_user(core.database, "second")
    staff = create_user(core.database, "staff")
    first_registration = core.registrations.register(
        first.user_id, ticket.ticket_type_id
    )
    second_registration = core.registrations.register(
        second.user_id, ticket.ticket_type_id
    )
    core.events.assign_staff(event.organizer_id, event.event_id, staff.user_id)
    early_code = core.check_in.generate_dynamic_code(
        first.user_id,
        first_registration.registration_id,
    )

    with pytest.raises(ConflictError, match="时间范围"):
        core.check_in.redeem(staff.user_id, event.event_id, early_code.code)

    core.current_time[0] = event.start_time - timedelta(minutes=30)
    with pytest.raises(ValidationError, match="过期"):
        core.check_in.redeem(staff.user_id, event.event_id, early_code.code)

    second_code = core.check_in.generate_dynamic_code(
        second.user_id,
        second_registration.registration_id,
    )
    core.current_time[0] += timedelta(seconds=31)
    with pytest.raises(ValidationError, match="过期"):
        core.check_in.redeem(staff.user_id, event.event_id, second_code.code)


def test_statistics_csv_export_and_admin_queries(
    core: SimpleNamespace,
    tmp_path: Path,
) -> None:
    event, ticket = publish_event(core, capacity=3)
    admin = create_user(core.database, "statistics-admin", (Role.ADMIN,))
    participants = [
        create_user(core.database, f"participant-{index}") for index in range(4)
    ]
    staff = create_user(core.database, "staff")
    registrations = [
        core.registrations.register(user.user_id, ticket.ticket_type_id)
        for user in participants
    ]
    core.events.assign_staff(event.organizer_id, event.event_id, staff.user_id)
    core.current_time[0] = event.start_time - timedelta(minutes=30)
    code = core.check_in.generate_dynamic_code(
        participants[0].user_id,
        registrations[0].registration_id,
    )
    core.check_in.redeem(staff.user_id, event.event_id, code.code)

    statistics = core.statistics.event_statistics(event.organizer_id, event.event_id)
    ticket_statistics = statistics.tickets[0]
    assert ticket_statistics.capacity == 3
    assert ticket_statistics.confirmed == 2
    assert ticket_statistics.waitlisted == 1
    assert ticket_statistics.checked_in == 1

    output = core.statistics.export_event_registrations(
        event.organizer_id,
        event.event_id,
        tmp_path / "registrations.csv",
    )
    with output.open(encoding="utf-8", newline="") as exported:
        rows = list(csv.reader(exported))
    assert len(rows) == 5
    assert rows[0] == [
        "学号",
        "用户名",
        "姓名",
        "场次",
        "票种",
        "状态",
        "报名时间",
        "签到时间",
    ]
    assert rows[1][5] == RegistrationStatus.CHECKED_IN.value

    platform = core.statistics.platform_statistics(admin.user_id)
    assert platform.user_count == 8
    assert platform.event_count == 1
    assert platform.registration_count == 4
    assert platform.check_in_count == 1
    assert core.statistics.list_logs(admin.user_id, action="REGISTER_EVENT")
    with pytest.raises(PermissionDeniedError):
        core.statistics.platform_statistics(participants[0].user_id)


def test_concurrent_registration_never_exceeds_capacity(
    core: SimpleNamespace,
) -> None:
    event, ticket = publish_event(core, capacity=1)
    participants = [
        create_user(core.database, f"concurrent-{index}") for index in range(6)
    ]
    database_path = core.database.path

    def register_independently(user_id: int) -> str:
        database = Database(database_path)
        try:
            service = RegistrationService(database, lambda: NOW)
            return service.register(user_id, ticket.ticket_type_id).status.value
        except ConflictError as error:
            return str(error)
        finally:
            database.close()

    with ThreadPoolExecutor(max_workers=6) as executor:
        results = list(
            executor.map(
                register_independently,
                [user.user_id for user in participants],
            )
        )

    assert results.count(RegistrationStatus.CONFIRMED.value) == 1
    assert results.count("活动名额和候补名额均已满") == 5
    assert (
        TicketTypeRepository(core.database)
        .get_by_id(ticket.ticket_type_id)
        .registered_count
        == 1
    )
    assert (
        len(RegistrationRepository(core.database).list_for_event(event.event_id)) == 1
    )
