import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ticketing.bootstrap import (
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    initialize_application,
)
from ticketing.database import Database
from ticketing.models.enums import (
    ApplicationStatus,
    EventStatus,
    RegistrationStatus,
    Role,
)
from ticketing.repositories.users import UserRepository
from ticketing.services.applications import OrganizerApplicationService
from ticketing.services.auth import AuthService
from ticketing.services.check_in import CheckInService
from ticketing.services.events import (
    CategoryService,
    EventInput,
    EventService,
    TicketTypeInput,
)
from ticketing.services.registrations import RegistrationService
from ticketing.services.statistics import StatisticsService
from ticketing.services.support import NotificationService

NOW = datetime(2026, 4, 1, 9, 0, tzinfo=UTC)


def test_complete_cross_role_business_flow(
    database: Database,
    tmp_path: Path,
) -> None:
    current_time = [NOW]

    def clock() -> datetime:
        return current_time[0]

    initialize_application(database)
    auth = AuthService(database, clock)
    applications = OrganizerApplicationService(database, clock)
    events = EventService(database, clock)
    registrations = RegistrationService(database, clock)
    check_in = CheckInService(database, clock)
    statistics = StatisticsService(database)
    notifications = NotificationService(database, clock)

    admin = auth.login(DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD)
    applicant = auth.register("20260001", "organizer", "password123", "Organizer")
    application = applications.submit(applicant.user_id, "Programming club president")
    reviewed = applications.review(
        admin.user_id,
        application.application_id,
        approve=True,
        comment="Qualified",
    )
    assert reviewed.status is ApplicationStatus.APPROVED
    organizer = UserRepository(database).get_by_id(applicant.user_id)
    assert Role.ORGANIZER in organizer.roles

    category = CategoryService(database).list_all(enabled_only=True)[0]
    event = events.create_event(
        organizer.user_id,
        EventInput(
            category_id=category.category_id,
            title="Complete Flow Event",
            start_time=NOW + timedelta(days=2),
            end_time=NOW + timedelta(days=2, hours=2),
            location="Main Hall",
            registration_deadline=NOW + timedelta(days=1),
            description="Complete acceptance flow",
            contact="organizer@example.com",
            ticket_types=(TicketTypeInput("Standard", 2),),
        ),
    )
    events.submit_for_review(organizer.user_id, event.event_id)
    published = events.review_event(
        admin.user_id,
        event.event_id,
        approve=True,
        comment="Approved",
    )
    assert published.status is EventStatus.PUBLISHED
    ticket = events.list_ticket_types(event.event_id)[0]

    participants = [
        auth.register(
            f"2026001{index}",
            f"participant-{index}",
            "password123",
            f"Participant {index}",
        )
        for index in range(3)
    ]
    first = registrations.register(participants[0].user_id, ticket.ticket_type_id)
    second = registrations.register(participants[1].user_id, ticket.ticket_type_id)
    waiting = registrations.register(participants[2].user_id, ticket.ticket_type_id)
    assert first.status is RegistrationStatus.CONFIRMED
    assert second.status is RegistrationStatus.CONFIRMED
    assert waiting.status is RegistrationStatus.WAITLISTED

    registrations.cancel(participants[0].user_id, first.registration_id)
    promoted = registrations.registrations.get_by_id(waiting.registration_id)
    assert promoted.status is RegistrationStatus.CONFIRMED
    assert any(
        "递补成功" in notification.content
        for notification in notifications.list_for_user(participants[2].user_id)
    )

    staff = auth.register("20260020", "staff", "password123", "Staff")
    events.assign_staff(organizer.user_id, event.event_id, staff.user_id)
    current_time[0] = event.start_time - timedelta(minutes=30)
    dynamic = check_in.generate_dynamic_code(
        participants[2].user_id,
        promoted.registration_id,
    )
    checked_in = check_in.redeem(staff.user_id, event.event_id, dynamic.code)
    assert checked_in.status is RegistrationStatus.CHECKED_IN

    event_statistics = statistics.event_statistics(organizer.user_id, event.event_id)
    ticket_statistics = event_statistics.tickets[0]
    assert ticket_statistics.confirmed == 1
    assert ticket_statistics.checked_in == 1
    assert ticket_statistics.waitlisted == 0

    output = statistics.export_event_registrations(
        organizer.user_id,
        event.event_id,
        tmp_path / "acceptance.csv",
    )
    with output.open(encoding="utf-8", newline="") as exported:
        rows = list(csv.reader(exported))
    assert len(rows) == 4
    assert {row[5] for row in rows[1:]} == {
        RegistrationStatus.CANCELLED.value,
        RegistrationStatus.CONFIRMED.value,
        RegistrationStatus.CHECKED_IN.value,
    }

    current_time[0] = event.end_time + timedelta(seconds=1)
    ended = events.end_due_events()
    assert [item.event_id for item in ended] == [event.event_id]
    assert events.get_event(event.event_id).status is EventStatus.ENDED
    assert (
        registrations.registrations.get_by_id(second.registration_id).status
        is RegistrationStatus.ABSENT
    )
    assert (
        registrations.registrations.get_by_id(promoted.registration_id).status
        is RegistrationStatus.CHECKED_IN
    )

    platform = statistics.platform_statistics(admin.user_id)
    assert platform.user_count == 6
    assert platform.event_count == 1
    assert platform.registration_count == 3
    assert platform.check_in_count == 1
    assert statistics.list_logs(admin.user_id, action="REDEEM_CHECK_IN")
