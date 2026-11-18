import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from ticketing.database import Database
from ticketing.models.entities import (
    AuditLog,
    Category,
    CheckInTicket,
    Event,
    Notification,
    OrganizerApplication,
    Registration,
    TicketType,
    User,
)
from ticketing.models.enums import (
    AccountStatus,
    ApplicationStatus,
    AuditResult,
    EventStatus,
    NotificationType,
    RegistrationStatus,
    Role,
)
from ticketing.repositories.events import (
    CategoryRepository,
    EventRepository,
    EventStaffRepository,
    TicketTypeRepository,
)
from ticketing.repositories.registrations import (
    CheckInTicketRepository,
    RegistrationRepository,
)
from ticketing.repositories.support import (
    AuditLogRepository,
    NotificationRepository,
    SettingsRepository,
)
from ticketing.repositories.users import (
    OrganizerApplicationRepository,
    UserRepository,
)

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


def create_user(
    database: Database,
    suffix: str = "1",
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


def create_event_with_ticket(
    database: Database,
    organizer_id: int,
) -> tuple[Event, TicketType]:
    category = CategoryRepository(database).create(
        Category(name="Lecture", enabled=True)
    )
    event = EventRepository(database).create(
        Event(
            organizer_id=organizer_id,
            category_id=category.category_id,
            title="Python lecture",
            start_time=NOW + timedelta(days=2),
            end_time=NOW + timedelta(days=2, hours=2),
            location="Room 101",
            registration_deadline=NOW + timedelta(days=1),
            description="Introduction",
            contact="organizer@example.com",
            status=EventStatus.DRAFT,
            created_at=NOW,
            updated_at=NOW,
        )
    )
    ticket = TicketTypeRepository(database).create(
        TicketType(event_id=event.event_id, name="Standard", capacity=2)
    )
    return event, ticket


def test_user_repository_maps_roles_and_updates_account(database: Database) -> None:
    repository = UserRepository(database)
    created = create_user(
        database,
        roles=(Role.PARTICIPANT, Role.ORGANIZER),
    )

    assert created.user_id is not None
    assert repository.get_by_id(created.user_id) == created
    assert repository.get_by_student_id("STUDENT-1") == created
    assert repository.get_by_username("USER-1") == created
    assert repository.list_all() == [created]

    repository.add_role(created.user_id, Role.CHECK_IN_STAFF)
    assert repository.update_password_hash(created.user_id, "new-hash")
    assert repository.update_account_status(created.user_id, AccountStatus.DISABLED)

    updated = repository.get_by_id(created.user_id)
    assert updated is not None
    assert updated.password_hash == "new-hash"
    assert updated.account_status is AccountStatus.DISABLED
    assert set(updated.roles) == {
        Role.PARTICIPANT,
        Role.ORGANIZER,
        Role.CHECK_IN_STAFF,
    }


def test_user_student_id_is_unique(database: Database) -> None:
    create_user(database)

    with pytest.raises(sqlite3.IntegrityError):
        UserRepository(database).create(
            User(
                student_id="STUDENT-1",
                username="different",
                password_hash="hash",
                name="Different",
                account_status=AccountStatus.ACTIVE,
                created_at=NOW,
            )
        )


def test_organizer_application_lifecycle(database: Database) -> None:
    user = create_user(database)
    admin = create_user(database, suffix="admin", roles=(Role.ADMIN,))
    repository = OrganizerApplicationRepository(database)
    application = repository.create(
        OrganizerApplication(
            user_id=user.user_id,
            material="Club president",
            status=ApplicationStatus.PENDING,
            submitted_at=NOW,
        )
    )

    assert repository.get_pending_for_user(user.user_id) == application
    assert repository.list_pending() == [application]
    with pytest.raises(sqlite3.IntegrityError):
        repository.create(
            OrganizerApplication(
                user_id=user.user_id,
                material="Duplicate",
                status=ApplicationStatus.PENDING,
                submitted_at=NOW,
            )
        )

    reviewed = replace(
        application,
        status=ApplicationStatus.APPROVED,
        reviewed_at=NOW + timedelta(hours=1),
        reviewer_id=admin.user_id,
        review_comment="Approved",
    )
    repository.update(reviewed)

    assert repository.get_by_id(application.application_id) == reviewed
    assert repository.get_pending_for_user(user.user_id) is None
    assert repository.list_for_user(user.user_id) == [reviewed]


def test_event_ticket_and_staff_repositories(database: Database) -> None:
    organizer = create_user(database, roles=(Role.ORGANIZER,))
    staff = create_user(database, suffix="staff")
    event, ticket = create_event_with_ticket(database, organizer.user_id)

    events = EventRepository(database)
    tickets = TicketTypeRepository(database)
    staff_repository = EventStaffRepository(database)

    assert events.get_by_id(event.event_id) == event
    assert events.list_all() == [event]
    assert events.list_by_organizer(organizer.user_id) == [event]
    assert events.list_by_status(EventStatus.DRAFT) == [event]
    assert tickets.get_by_id(ticket.ticket_type_id) == ticket
    assert tickets.list_for_event(event.event_id) == [ticket]

    published = replace(
        event,
        status=EventStatus.PUBLISHED,
        updated_at=NOW + timedelta(hours=1),
    )
    events.update(published)
    tickets.update(replace(ticket, registered_count=1))
    assert events.get_by_id(event.event_id) == published
    assert tickets.get_by_id(ticket.ticket_type_id).registered_count == 1

    staff_repository.assign(event.event_id, staff.user_id)
    staff_repository.assign(event.event_id, staff.user_id)
    assert staff_repository.is_assigned(event.event_id, staff.user_id)
    assert staff_repository.list_user_ids(event.event_id) == [staff.user_id]
    assert staff_repository.list_event_ids(staff.user_id) == [event.event_id]
    assert staff_repository.remove(event.event_id, staff.user_id)
    assert not staff_repository.is_assigned(event.event_id, staff.user_id)


def test_event_time_and_ticket_capacity_constraints(database: Database) -> None:
    organizer = create_user(database, roles=(Role.ORGANIZER,))
    event, ticket = create_event_with_ticket(database, organizer.user_id)

    with pytest.raises(sqlite3.IntegrityError):
        EventRepository(database).create(
            replace(
                event,
                event_id=None,
                start_time=event.end_time,
                end_time=event.start_time,
            )
        )

    with pytest.raises(sqlite3.IntegrityError):
        TicketTypeRepository(database).update(
            replace(ticket, registered_count=ticket.capacity + 1)
        )


def test_registration_and_check_in_ticket_repositories(database: Database) -> None:
    organizer = create_user(database, roles=(Role.ORGANIZER,))
    participant = create_user(database, suffix="participant")
    event, ticket = create_event_with_ticket(database, organizer.user_id)
    registrations = RegistrationRepository(database)
    check_in_tickets = CheckInTicketRepository(database)

    confirmed = registrations.create(
        Registration(
            user_id=participant.user_id,
            event_id=event.event_id,
            ticket_type_id=ticket.ticket_type_id,
            status=RegistrationStatus.CONFIRMED,
            registered_at=NOW,
        )
    )

    assert registrations.get_by_id(confirmed.registration_id) == confirmed
    assert (
        registrations.find_current_for_user_event(
            participant.user_id,
            event.event_id,
        )
        == confirmed
    )
    assert registrations.list_for_user(participant.user_id) == [confirmed]
    assert registrations.list_for_event(event.event_id) == [confirmed]
    assert (
        registrations.count_with_status(
            ticket.ticket_type_id,
            RegistrationStatus.CONFIRMED,
        )
        == 1
    )

    with pytest.raises(sqlite3.IntegrityError):
        registrations.create(replace(confirmed, registration_id=None))

    check_in_ticket = check_in_tickets.create(
        CheckInTicket(registration_id=confirmed.registration_id, generated_at=NOW)
    )
    redeemed = replace(check_in_ticket, redeemed_at=NOW + timedelta(days=2))
    check_in_tickets.update(redeemed)
    assert check_in_tickets.get_by_id(check_in_ticket.ticket_id) == redeemed
    assert (
        check_in_tickets.get_by_registration_id(confirmed.registration_id) == redeemed
    )

    cancelled = replace(confirmed, status=RegistrationStatus.CANCELLED)
    registrations.update(cancelled)
    waitlisted = registrations.create(
        Registration(
            user_id=participant.user_id,
            event_id=event.event_id,
            ticket_type_id=ticket.ticket_type_id,
            status=RegistrationStatus.WAITLISTED,
            queue_position=1,
            registered_at=NOW + timedelta(minutes=5),
        )
    )
    assert registrations.list_waitlisted(ticket.ticket_type_id) == [waitlisted]


def test_notification_audit_log_and_settings_repositories(
    database: Database,
) -> None:
    user = create_user(database)
    other_user = create_user(database, suffix="other")
    notifications = NotificationRepository(database)
    notification = notifications.create(
        Notification(
            user_id=user.user_id,
            type=NotificationType.EVENT_REVIEW,
            content="Event approved",
            event_key="1",
            created_at=NOW,
        )
    )

    assert notifications.get_by_id(notification.notification_id) == notification
    assert notifications.list_for_user(user.user_id, unread_only=True) == [notification]
    assert notifications.count_unread(user.user_id) == 1
    assert not notifications.mark_read(
        notification.notification_id,
        other_user.user_id,
    )
    assert notifications.mark_read(notification.notification_id, user.user_id)
    assert notifications.count_unread(user.user_id) == 0

    logs = AuditLogRepository(database)
    success_log = logs.create(
        AuditLog(
            actor_id=user.user_id,
            action="LOGIN",
            entity_type="USER",
            entity_id=str(user.user_id),
            result=AuditResult.SUCCESS,
            details="Login succeeded",
            created_at=NOW,
        )
    )
    logs.create(
        AuditLog(
            action="LOGIN",
            entity_type="USER",
            result=AuditResult.FAILURE,
            details="Login failed",
            created_at=NOW,
        )
    )
    assert logs.list_recent(actor_id=user.user_id) == [success_log]
    assert len(logs.list_recent(action="LOGIN", limit=1)) == 1

    settings = SettingsRepository(database)
    assert settings.get("missing") is None
    settings.set("secret", "first")
    settings.set("secret", "second")
    assert settings.get("secret") == "second"
