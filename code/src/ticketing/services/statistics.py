import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ticketing.database import Database
from ticketing.errors import NotFoundError, PermissionDeniedError
from ticketing.models.entities import AuditLog, Event
from ticketing.models.enums import RegistrationStatus, Role
from ticketing.repositories.events import (
    EventRepository,
    EventSessionRepository,
    TicketTypeRepository,
)
from ticketing.repositories.registrations import RegistrationRepository
from ticketing.repositories.support import AuditLogRepository
from ticketing.repositories.users import UserRepository
from ticketing.services.access import AccessControl


@dataclass(frozen=True, slots=True)
class TicketStatistics:
    ticket_type_id: int
    name: str
    capacity: int
    confirmed: int
    waitlisted: int
    checked_in: int
    absent: int
    cancelled: int


@dataclass(frozen=True, slots=True)
class SessionStatistics:
    session_id: int
    name: str
    tickets: tuple[TicketStatistics, ...]


@dataclass(frozen=True, slots=True)
class EventStatistics:
    event_id: int
    title: str
    sessions: tuple[SessionStatistics, ...]

    @property
    def tickets(self) -> tuple[TicketStatistics, ...]:
        return tuple(ticket for session in self.sessions for ticket in session.tickets)


@dataclass(frozen=True, slots=True)
class PlatformStatistics:
    user_count: int
    event_count: int
    published_event_count: int
    registration_count: int
    check_in_count: int


class StatisticsService:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.access = AccessControl(database)
        self.events = EventRepository(database)
        self.sessions = EventSessionRepository(database)
        self.ticket_types = TicketTypeRepository(database)
        self.registrations = RegistrationRepository(database)
        self.users = UserRepository(database)
        self.logs = AuditLogRepository(database)

    def event_statistics(self, actor_id: int, event_id: int) -> EventStatistics:
        event = self._authorize_event(actor_id, event_id)
        session_statistics = []
        for session in self.sessions.list_for_event(event_id):
            tickets = []
            for ticket in self.ticket_types.list_for_session(session.session_id):
                tickets.append(
                    TicketStatistics(
                        ticket_type_id=ticket.ticket_type_id,
                        name=ticket.name,
                        capacity=ticket.capacity,
                        confirmed=self._count(
                            ticket.ticket_type_id,
                            RegistrationStatus.CONFIRMED,
                        ),
                        waitlisted=self._count(
                            ticket.ticket_type_id,
                            RegistrationStatus.WAITLISTED,
                        ),
                        checked_in=self._count(
                            ticket.ticket_type_id,
                            RegistrationStatus.CHECKED_IN,
                        ),
                        absent=self._count(
                            ticket.ticket_type_id,
                            RegistrationStatus.ABSENT,
                        ),
                        cancelled=self._count(
                            ticket.ticket_type_id,
                            RegistrationStatus.CANCELLED,
                        ),
                    )
                )
            session_statistics.append(
                SessionStatistics(
                    session_id=session.session_id,
                    name=session.name,
                    tickets=tuple(tickets),
                )
            )
        return EventStatistics(
            event_id=event_id,
            title=event.title,
            sessions=tuple(session_statistics),
        )

    def export_event_registrations(
        self,
        actor_id: int,
        event_id: int,
        destination: str | Path,
    ) -> Path:
        self._authorize_event(actor_id, event_id)
        output_path = Path(destination)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tickets = {
            ticket.ticket_type_id: ticket.name
            for ticket in self.ticket_types.list_for_event(event_id)
        }
        sessions = {
            session.session_id: session.name
            for session in self.sessions.list_for_event(event_id)
        }
        users = {user.user_id: user for user in self.users.list_all()}

        with output_path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(
                (
                    "学号",
                    "用户名",
                    "姓名",
                    "场次",
                    "票种",
                    "状态",
                    "报名时间",
                    "签到时间",
                )
            )
            for registration in self.registrations.list_for_event(event_id):
                user = users[registration.user_id]
                writer.writerow(
                    (
                        user.student_id,
                        user.username,
                        user.name,
                        sessions[registration.session_id],
                        tickets[registration.ticket_type_id],
                        registration.status.value,
                        registration.registered_at.isoformat(),
                        registration.checked_in_at.isoformat()
                        if registration.checked_in_at
                        else "",
                    )
                )
        return output_path

    def platform_statistics(self, actor_id: int) -> PlatformStatistics:
        self.access.require_role(actor_id, Role.ADMIN)
        connection = self.database.connection
        return PlatformStatistics(
            user_count=self._scalar(connection, "SELECT COUNT(*) FROM users"),
            event_count=self._scalar(connection, "SELECT COUNT(*) FROM events"),
            published_event_count=self._scalar(
                connection,
                "SELECT COUNT(*) FROM events WHERE status = 'PUBLISHED'",
            ),
            registration_count=self._scalar(
                connection,
                "SELECT COUNT(*) FROM registrations",
            ),
            check_in_count=self._scalar(
                connection,
                "SELECT COUNT(*) FROM registrations WHERE status = 'CHECKED_IN'",
            ),
        )

    def list_logs(
        self,
        actor_id: int,
        *,
        limit: int = 500,
        action: str | None = None,
    ) -> list[AuditLog]:
        self.access.require_role(actor_id, Role.ADMIN)
        return self.logs.list_recent(limit=limit, action=action)

    def _authorize_event(self, actor_id: int, event_id: int) -> Event:
        actor = self.access.get_active_user(actor_id)
        event = self.events.get_by_id(event_id)
        if event is None:
            raise NotFoundError("活动不存在")
        if Role.ADMIN not in actor.roles and event.organizer_id != actor_id:
            raise PermissionDeniedError("只能查看或导出自己活动的数据")
        return event

    def _count(
        self,
        ticket_type_id: int,
        status: RegistrationStatus,
    ) -> int:
        return self.registrations.count_with_status(ticket_type_id, status)

    @staticmethod
    def _scalar(connection: sqlite3.Connection, query: str) -> int:
        return int(connection.execute(query).fetchone()[0])
