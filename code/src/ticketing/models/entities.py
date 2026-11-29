from dataclasses import dataclass
from datetime import datetime

from .enums import (
    AccountStatus,
    ApplicationStatus,
    AuditResult,
    EventStatus,
    NotificationType,
    RegistrationStatus,
    Role,
    SessionStatus,
)


@dataclass(frozen=True, slots=True)
class User:
    student_id: str
    username: str
    password_hash: str
    name: str
    account_status: AccountStatus
    created_at: datetime
    roles: tuple[Role, ...] = ()
    user_id: int | None = None


@dataclass(frozen=True, slots=True)
class OrganizerApplication:
    user_id: int
    material: str
    status: ApplicationStatus
    submitted_at: datetime
    reviewed_at: datetime | None = None
    reviewer_id: int | None = None
    review_comment: str | None = None
    application_id: int | None = None


@dataclass(frozen=True, slots=True)
class Category:
    name: str
    enabled: bool
    category_id: int | None = None


@dataclass(frozen=True, slots=True)
class Event:
    organizer_id: int
    category_id: int
    title: str
    start_time: datetime
    end_time: datetime
    location: str
    registration_deadline: datetime
    description: str
    contact: str
    status: EventStatus
    created_at: datetime
    updated_at: datetime
    review_comment: str | None = None
    event_id: int | None = None


@dataclass(frozen=True, slots=True)
class EventSession:
    event_id: int
    name: str
    start_time: datetime
    end_time: datetime
    location: str
    registration_deadline: datetime
    status: SessionStatus = SessionStatus.SCHEDULED
    session_id: int | None = None


@dataclass(frozen=True, slots=True)
class TicketType:
    event_id: int
    name: str
    capacity: int
    registered_count: int = 0
    session_id: int | None = None
    ticket_type_id: int | None = None


@dataclass(frozen=True, slots=True)
class Registration:
    user_id: int
    event_id: int
    ticket_type_id: int
    status: RegistrationStatus
    registered_at: datetime
    session_id: int | None = None
    queue_position: int | None = None
    checked_in_at: datetime | None = None
    registration_id: int | None = None


@dataclass(frozen=True, slots=True)
class CheckInTicket:
    registration_id: int
    generated_at: datetime
    redeemed_at: datetime | None = None
    ticket_id: int | None = None


@dataclass(frozen=True, slots=True)
class Notification:
    user_id: int
    type: NotificationType
    content: str
    created_at: datetime
    event_key: str | None = None
    read_status: bool = False
    notification_id: int | None = None


@dataclass(frozen=True, slots=True)
class AuditLog:
    action: str
    entity_type: str
    result: AuditResult
    details: str
    created_at: datetime
    actor_id: int | None = None
    entity_id: str | None = None
    log_id: int | None = None
