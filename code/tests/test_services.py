from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from ticketing.bootstrap import (
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    initialize_application,
)
from ticketing.database import Database
from ticketing.errors import (
    AuthenticationError,
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from ticketing.models.entities import Registration, User
from ticketing.models.enums import (
    AccountStatus,
    ApplicationStatus,
    EventStatus,
    NotificationType,
    RegistrationStatus,
    Role,
)
from ticketing.repositories.events import TicketTypeRepository
from ticketing.repositories.registrations import RegistrationRepository
from ticketing.repositories.support import AuditLogRepository, NotificationRepository
from ticketing.repositories.users import UserRepository
from ticketing.security import hash_password
from ticketing.services.admin import AdminService
from ticketing.services.applications import OrganizerApplicationService
from ticketing.services.auth import AuthService
from ticketing.services.events import (
    CategoryService,
    EventInput,
    EventService,
    TicketTypeInput,
)
from ticketing.services.support import NotificationService

NOW = datetime(2026, 2, 1, 8, 0, tzinfo=UTC)
PASSWORD = "password123"


@pytest.fixture
def services(database: Database) -> SimpleNamespace:
    def clock() -> datetime:
        return NOW

    event_service = EventService(database, clock)
    return SimpleNamespace(
        database=database,
        auth=AuthService(database, clock),
        applications=OrganizerApplicationService(database, clock),
        events=event_service,
        categories=CategoryService(database),
        notifications=NotificationService(database, clock),
        admin=AdminService(database, event_service),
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
            password_hash=hash_password(PASSWORD),
            name=f"User {suffix}",
            account_status=AccountStatus.ACTIVE,
            created_at=NOW,
            roles=roles,
        )
    )


def create_admin(database: Database) -> User:
    return create_user(database, "admin", (Role.ADMIN,))


def create_organizer(database: Database, suffix: str = "organizer") -> User:
    return create_user(
        database,
        suffix,
        (Role.PARTICIPANT, Role.ORGANIZER),
    )


def event_input(category_id: int) -> EventInput:
    return EventInput(
        category_id=category_id,
        title="Python Lecture",
        start_time=NOW + timedelta(days=2),
        end_time=NOW + timedelta(days=2, hours=2),
        location="Room 101",
        registration_deadline=NOW + timedelta(days=1),
        description="An introduction to Python",
        contact="organizer@example.com",
        ticket_types=(
            TicketTypeInput("Standard", 2),
            TicketTypeInput("VIP", 1),
        ),
    )


def create_category(database: Database, name: str = "Lecture"):
    from ticketing.models.entities import Category
    from ticketing.repositories.events import CategoryRepository

    return CategoryRepository(database).create(Category(name=name, enabled=True))


def publish_event(
    services: SimpleNamespace,
    organizer: User,
    admin: User,
    data: EventInput | None = None,
):
    if data is None:
        category = create_category(services.database)
        data = event_input(category.category_id)
    event = services.events.create_event(organizer.user_id, data)
    services.events.submit_for_review(organizer.user_id, event.event_id)
    return services.events.review_event(
        admin.user_id,
        event.event_id,
        approve=True,
        comment="Approved",
    )


def test_registration_login_and_password_security(
    services: SimpleNamespace,
) -> None:
    user = services.auth.register("20260001", "alice", PASSWORD, "Alice")

    assert user.roles == (Role.PARTICIPANT,)
    assert PASSWORD not in user.password_hash
    assert user.password_hash.startswith("scrypt$")
    assert services.auth.login("ALICE", PASSWORD).user_id == user.user_id

    with pytest.raises(AuthenticationError, match="用户名或密码错误"):
        services.auth.login("alice", "wrong-password")
    with pytest.raises(ConflictError, match="已存在"):
        services.auth.register("20260001", "different", PASSWORD, "Different")
    with pytest.raises(ValidationError, match="密码长度"):
        services.auth.register("20260002", "bob", "short", "Bob")

    failure_logs = AuditLogRepository(services.database).list_recent(action="LOGIN")
    assert any(log.result.value == "FAILURE" for log in failure_logs)


def test_bootstrap_is_idempotent_and_admin_can_login(
    services: SimpleNamespace,
) -> None:
    initialize_application(services.database)
    initialize_application(services.database)

    admin = services.auth.login(DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD)
    assert Role.ADMIN in admin.roles
    assert len(services.categories.list_all()) == 3
    assert len(UserRepository(services.database).list_all()) == 1


def test_organizer_application_review_grants_role_and_notifies(
    services: SimpleNamespace,
) -> None:
    user = services.auth.register("20260001", "alice", PASSWORD, "Alice")
    admin = create_admin(services.database)
    application = services.applications.submit(
        user.user_id,
        "President of the programming club",
    )

    with pytest.raises(ConflictError, match="待审核"):
        services.applications.submit(user.user_id, "Duplicate")
    with pytest.raises(PermissionDeniedError):
        services.applications.review(
            user.user_id,
            application.application_id,
            approve=True,
            comment="",
        )

    reviewed = services.applications.review(
        admin.user_id,
        application.application_id,
        approve=True,
        comment="Qualified",
    )

    assert reviewed.status is ApplicationStatus.APPROVED
    updated = UserRepository(services.database).get_by_id(user.user_id)
    assert Role.ORGANIZER in updated.roles
    notifications = services.notifications.list_for_user(user.user_id)
    assert len(notifications) == 1
    assert notifications[0].type is NotificationType.ORGANIZER_APPLICATION
    assert services.applications.list_pending(admin.user_id) == []


def test_rejected_organizer_application_requires_reason(
    services: SimpleNamespace,
) -> None:
    user = create_user(services.database, "applicant")
    admin = create_admin(services.database)
    application = services.applications.submit(user.user_id, "Material")

    with pytest.raises(ValidationError, match="原因"):
        services.applications.review(
            admin.user_id,
            application.application_id,
            approve=False,
            comment=" ",
        )


def test_event_must_follow_review_state_machine(
    services: SimpleNamespace,
) -> None:
    organizer = create_organizer(services.database)
    admin = create_admin(services.database)
    category = create_category(services.database)
    data = event_input(category.category_id)

    event = services.events.create_event(organizer.user_id, data)
    tickets = TicketTypeRepository(services.database).list_for_event(event.event_id)
    assert event.status is EventStatus.DRAFT
    assert [ticket.capacity for ticket in tickets] == [2, 1]

    with pytest.raises(ConflictError, match="待审核"):
        services.events.review_event(
            admin.user_id,
            event.event_id,
            approve=True,
            comment="",
        )
    with pytest.raises(PermissionDeniedError):
        services.events.review_event(
            organizer.user_id,
            event.event_id,
            approve=True,
            comment="",
        )

    submitted = services.events.submit_for_review(organizer.user_id, event.event_id)
    assert submitted.status is EventStatus.PENDING_REVIEW
    published = services.events.review_event(
        admin.user_id,
        event.event_id,
        approve=True,
        comment="Approved",
    )
    assert published.status is EventStatus.PUBLISHED

    with pytest.raises(ConflictError, match="可以编辑"):
        services.events.update_event(organizer.user_id, event.event_id, data)
    with pytest.raises(ConflictError, match="不能提交审核"):
        services.events.submit_for_review(organizer.user_id, event.event_id)


def test_rejected_event_can_be_edited_and_resubmitted(
    services: SimpleNamespace,
) -> None:
    organizer = create_organizer(services.database)
    admin = create_admin(services.database)
    category = create_category(services.database)
    data = event_input(category.category_id)
    event = services.events.create_event(organizer.user_id, data)
    services.events.submit_for_review(organizer.user_id, event.event_id)

    rejected = services.events.review_event(
        admin.user_id,
        event.event_id,
        approve=False,
        comment="Missing safety plan",
    )
    assert rejected.status is EventStatus.REJECTED

    services.events.update_event(organizer.user_id, event.event_id, data)
    resubmitted = services.events.submit_for_review(organizer.user_id, event.event_id)
    assert resubmitted.status is EventStatus.PENDING_REVIEW
    assert resubmitted.review_comment is None


def test_organizer_cannot_manage_another_organizers_event(
    services: SimpleNamespace,
) -> None:
    organizer = create_organizer(services.database)
    other = create_organizer(services.database, "other")
    category = create_category(services.database)
    event = services.events.create_event(
        organizer.user_id,
        event_input(category.category_id),
    )

    with pytest.raises(PermissionDeniedError, match="自己"):
        services.events.submit_for_review(other.user_id, event.event_id)
    with pytest.raises(PermissionDeniedError, match="自己"):
        services.events.assign_staff(other.user_id, event.event_id, organizer.user_id)


def test_staff_assignment_grants_role_and_checks_ownership(
    services: SimpleNamespace,
) -> None:
    organizer = create_organizer(services.database)
    staff = create_user(services.database, "staff")
    category = create_category(services.database)
    event = services.events.create_event(
        organizer.user_id,
        event_input(category.category_id),
    )

    services.events.assign_staff(organizer.user_id, event.event_id, staff.user_id)

    assert services.events.staff.is_assigned(event.event_id, staff.user_id)
    assert (
        Role.CHECK_IN_STAFF
        in UserRepository(services.database).get_by_id(staff.user_id).roles
    )
    services.events.remove_staff(organizer.user_id, event.event_id, staff.user_id)
    assert not services.events.staff.is_assigned(event.event_id, staff.user_id)


def test_cancel_published_event_cancels_registrations_and_notifies(
    services: SimpleNamespace,
) -> None:
    organizer = create_organizer(services.database)
    admin = create_admin(services.database)
    participant = create_user(services.database, "participant")
    waiting_user = create_user(services.database, "waiting")
    event = publish_event(services, organizer, admin)
    ticket = TicketTypeRepository(services.database).list_for_event(event.event_id)[0]
    registrations = RegistrationRepository(services.database)
    confirmed = registrations.create(
        Registration(
            user_id=participant.user_id,
            event_id=event.event_id,
            ticket_type_id=ticket.ticket_type_id,
            status=RegistrationStatus.CONFIRMED,
            registered_at=NOW,
        )
    )
    waitlisted = registrations.create(
        Registration(
            user_id=waiting_user.user_id,
            event_id=event.event_id,
            ticket_type_id=ticket.ticket_type_id,
            status=RegistrationStatus.WAITLISTED,
            queue_position=1,
            registered_at=NOW,
        )
    )

    cancelled = services.events.cancel_event(
        admin.user_id,
        event.event_id,
        "Venue unavailable",
    )

    assert cancelled.status is EventStatus.CANCELLED
    assert registrations.get_by_id(confirmed.registration_id).status is (
        RegistrationStatus.CANCELLED
    )
    updated_waitlist = registrations.get_by_id(waitlisted.registration_id)
    assert updated_waitlist.status is RegistrationStatus.CANCELLED
    assert updated_waitlist.queue_position is None
    notifications = NotificationRepository(services.database)
    assert notifications.list_for_user(participant.user_id)[0].type is (
        NotificationType.EVENT_CANCELLED
    )
    assert notifications.list_for_user(waiting_user.user_id)[0].type is (
        NotificationType.EVENT_CANCELLED
    )


def test_end_due_events_marks_absence_and_cancels_waitlist(
    database: Database,
) -> None:
    current_time = [NOW]
    event_service = EventService(database, lambda: current_time[0])
    services = SimpleNamespace(database=database, events=event_service)
    organizer = create_organizer(database)
    admin = create_admin(database)
    category = create_category(database)
    data = EventInput(
        category_id=category.category_id,
        title="Short event",
        start_time=NOW + timedelta(hours=1),
        end_time=NOW + timedelta(hours=2),
        location="Hall",
        registration_deadline=NOW + timedelta(minutes=30),
        description="Description",
        contact="Contact",
        ticket_types=(TicketTypeInput("Standard", 3),),
    )
    event = publish_event(services, organizer, admin, data)
    ticket = TicketTypeRepository(database).list_for_event(event.event_id)[0]
    registrations = RegistrationRepository(database)
    statuses = (
        RegistrationStatus.CONFIRMED,
        RegistrationStatus.WAITLISTED,
        RegistrationStatus.CHECKED_IN,
    )
    created = []
    for index, status in enumerate(statuses):
        user = create_user(database, f"participant-{index}")
        created.append(
            registrations.create(
                Registration(
                    user_id=user.user_id,
                    event_id=event.event_id,
                    ticket_type_id=ticket.ticket_type_id,
                    status=status,
                    queue_position=1
                    if status is RegistrationStatus.WAITLISTED
                    else None,
                    registered_at=NOW,
                    checked_in_at=NOW
                    if status is RegistrationStatus.CHECKED_IN
                    else None,
                )
            )
        )

    assert event_service.end_due_events() == []
    current_time[0] = NOW + timedelta(hours=3)
    ended = event_service.end_due_events()

    assert len(ended) == 1
    assert ended[0].status is EventStatus.ENDED
    assert registrations.get_by_id(created[0].registration_id).status is (
        RegistrationStatus.ABSENT
    )
    assert registrations.get_by_id(created[1].registration_id).status is (
        RegistrationStatus.CANCELLED
    )
    assert registrations.get_by_id(created[2].registration_id).status is (
        RegistrationStatus.CHECKED_IN
    )
    assert event_service.end_due_events() == []


def test_disabling_organizer_cancels_published_events_and_blocks_login(
    services: SimpleNamespace,
) -> None:
    organizer = create_organizer(services.database)
    admin = create_admin(services.database)
    event = publish_event(services, organizer, admin)

    services.admin.disable_user(admin.user_id, organizer.user_id)

    disabled = UserRepository(services.database).get_by_id(organizer.user_id)
    assert disabled.account_status is AccountStatus.DISABLED
    assert services.events.events.get_by_id(event.event_id).status is (
        EventStatus.CANCELLED
    )
    with pytest.raises(AuthenticationError, match="禁用"):
        services.auth.login(organizer.username, PASSWORD)
    with pytest.raises(ConflictError, match="自己"):
        services.admin.disable_user(admin.user_id, admin.user_id)


def test_application_review_rolls_back_when_notification_fails(
    services: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = create_user(services.database, "applicant")
    admin = create_admin(services.database)
    application = services.applications.submit(user.user_id, "Material")

    def fail_notification(*_: object, **__: object) -> None:
        raise RuntimeError("notification failure")

    monkeypatch.setattr(
        services.applications.notifications,
        "send",
        fail_notification,
    )
    with pytest.raises(RuntimeError, match="notification failure"):
        services.applications.review(
            admin.user_id,
            application.application_id,
            approve=True,
            comment="Approved",
        )

    stored = services.applications.applications.get_by_id(application.application_id)
    assert stored.status is ApplicationStatus.PENDING
    assert (
        Role.ORGANIZER
        not in UserRepository(services.database).get_by_id(user.user_id).roles
    )
