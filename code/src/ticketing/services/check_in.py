import base64
import hashlib
import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from ticketing.clock import utc_now
from ticketing.database import Database
from ticketing.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    TicketingError,
    ValidationError,
)
from ticketing.models.entities import Event, EventSession, Registration
from ticketing.models.enums import (
    AuditResult,
    EventStatus,
    RegistrationStatus,
    Role,
    SessionStatus,
)
from ticketing.repositories.events import (
    EventRepository,
    EventSessionRepository,
    EventStaffRepository,
)
from ticketing.repositories.registrations import (
    CheckInTicketRepository,
    RegistrationRepository,
)
from ticketing.repositories.support import SettingsRepository
from ticketing.services.access import AccessControl
from ticketing.services.support import AuditService

CODE_WINDOW_SECONDS = 30
SIGNING_KEY_SETTING = "check_in_signing_key"


@dataclass(frozen=True, slots=True)
class DynamicCode:
    code: str
    expires_at: datetime


class CheckInService:
    def __init__(
        self,
        database: Database,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database = database
        self.clock = clock
        self.access = AccessControl(database)
        self.events = EventRepository(database)
        self.sessions = EventSessionRepository(database)
        self.staff = EventStaffRepository(database)
        self.registrations = RegistrationRepository(database)
        self.tickets = CheckInTicketRepository(database)
        self.settings = SettingsRepository(database)
        self.audit = AuditService(database, clock)

    def generate_dynamic_code(self, actor_id: int, registration_id: int) -> DynamicCode:
        self.access.get_active_user(actor_id)
        registration = self.registrations.get_by_id(registration_id)
        if registration is None or registration.user_id != actor_id:
            raise NotFoundError("报名记录不存在或不属于当前用户")
        if registration.status is not RegistrationStatus.CONFIRMED:
            raise ConflictError("只有成功报名的记录可以出示签到码")
        session = self.sessions.get_by_id(registration.session_id)
        if session is None:
            raise NotFoundError("活动场次不存在")
        event = self.events.get_by_id(session.event_id)
        if event is None:
            raise NotFoundError("活动不存在")
        now = self.clock()
        if event.status is not EventStatus.PUBLISHED:
            raise ConflictError("活动已取消或结束，不能出示签到码")
        if session.status is not SessionStatus.SCHEDULED or now >= session.end_time:
            raise ConflictError("场次已取消或结束，不能出示签到码")
        ticket = self.tickets.get_by_registration_id(registration_id)
        if ticket is None:
            raise NotFoundError("签到凭证不存在")

        window = self._window(now)
        signature = self._sign(ticket.ticket_id, window)
        return DynamicCode(
            code=f"{ticket.ticket_id}.{window}.{signature}",
            expires_at=datetime.fromtimestamp(
                (window + 1) * CODE_WINDOW_SECONDS,
                UTC,
            ),
        )

    def list_assigned_sessions(self, actor_id: int) -> list[EventSession]:
        self.access.require_role(actor_id, Role.CHECK_IN_STAFF)
        sessions = []
        for event_id in self.staff.list_event_ids(actor_id):
            sessions.extend(
                session
                for session in self.sessions.list_for_event(event_id)
                if session.status is SessionStatus.SCHEDULED
            )
        return sorted(sessions, key=lambda session: session.start_time)

    def list_assigned_events(self, actor_id: int) -> list[Event]:
        self.access.require_role(actor_id, Role.CHECK_IN_STAFF)
        return [
            event
            for event_id in self.staff.list_event_ids(actor_id)
            if (event := self.events.get_by_id(event_id)) is not None
        ]

    def redeem(self, actor_id: int, session_id: int, code: str) -> Registration:
        try:
            return self._redeem(actor_id, session_id, code.strip())
        except TicketingError as error:
            self.audit.record(
                actor_id,
                "REDEEM_CHECK_IN",
                "SESSION",
                session_id,
                str(error),
                AuditResult.FAILURE,
            )
            raise

    def _redeem(self, actor_id: int, session_id: int, code: str) -> Registration:
        self.access.require_role(actor_id, Role.CHECK_IN_STAFF)
        session = self.sessions.get_by_id(session_id)
        if session is None:
            raise NotFoundError("活动场次不存在")
        event = self.events.get_by_id(session.event_id)
        if event is None:
            raise NotFoundError("活动不存在")
        if not self.staff.is_assigned(session.event_id, actor_id):
            raise PermissionDeniedError("你不是该活动的检票人员")
        now = self.clock()
        if event.status is not EventStatus.PUBLISHED:
            raise ConflictError("活动当前不能验票")
        if session.status is not SessionStatus.SCHEDULED:
            raise ConflictError("场次已取消或结束，不能验票")
        if now < session.start_time - timedelta(minutes=60) or now > session.end_time:
            raise ConflictError("当前时间不在该场次的验票时间范围内")
        ticket_id, window, signature = self._parse_code(code)
        expected = self._sign(ticket_id, window)
        if not hmac.compare_digest(signature, expected):
            raise ValidationError("动态签到码无效")
        if window != self._window(now):
            raise ValidationError("动态签到码已过期")

        with self.database.transaction(immediate=True):
            ticket = self.tickets.get_by_id(ticket_id)
            if ticket is None or ticket.redeemed_at is not None:
                raise ConflictError("签到凭证不存在或已核销")
            registration = self.registrations.get_by_id(ticket.registration_id)
            if registration is None:
                raise NotFoundError("报名记录不存在")
            if registration.session_id != session_id:
                raise ValidationError("签到码不属于当前场次")
            if registration.status is not RegistrationStatus.CONFIRMED:
                raise ConflictError("报名记录已签到或不可验票")
            checked_in = replace(
                registration,
                status=RegistrationStatus.CHECKED_IN,
                checked_in_at=now,
            )
            self.registrations.update(checked_in)
            self.tickets.update(replace(ticket, redeemed_at=now))
            self.audit.record(
                actor_id,
                "REDEEM_CHECK_IN",
                "REGISTRATION",
                registration.registration_id,
                f"场次 {session_id} 验票核销成功",
            )
            return checked_in

    def _signing_key(self) -> bytes:
        encoded = self.settings.get(SIGNING_KEY_SETTING)
        if encoded is None:
            with self.database.transaction(immediate=True):
                encoded = self.settings.get(SIGNING_KEY_SETTING)
                if encoded is None:
                    encoded = secrets.token_urlsafe(32)
                    self.settings.set(SIGNING_KEY_SETTING, encoded)
        return encoded.encode("ascii")

    def _sign(self, ticket_id: int, window: int) -> str:
        digest = hmac.new(
            self._signing_key(),
            f"{ticket_id}:{window}".encode("ascii"),
            hashlib.sha256,
        ).digest()
        return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

    @staticmethod
    def _window(value: datetime) -> int:
        return int(value.timestamp()) // CODE_WINDOW_SECONDS

    @staticmethod
    def _parse_code(code: str) -> tuple[int, int, str]:
        parts = code.split(".")
        if len(parts) != 3:
            raise ValidationError("动态签到码格式无效")
        try:
            ticket_id = int(parts[0])
            window = int(parts[1])
        except ValueError as error:
            raise ValidationError("动态签到码格式无效") from error
        if ticket_id <= 0 or window < 0 or not parts[2]:
            raise ValidationError("动态签到码格式无效")
        return ticket_id, window, parts[2]
