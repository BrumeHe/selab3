from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from ticketing.clock import utc_now
from ticketing.database import Database
from ticketing.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    TicketingError,
)
from ticketing.models.entities import CheckInTicket, Event, Registration
from ticketing.models.enums import (
    AuditResult,
    EventStatus,
    NotificationType,
    RegistrationStatus,
    Role,
    SessionStatus,
)
from ticketing.repositories.events import (
    EventRepository,
    EventSessionRepository,
    EventStaffRepository,
    TicketTypeRepository,
)
from ticketing.repositories.registrations import (
    CheckInTicketRepository,
    RegistrationRepository,
)
from ticketing.services.access import AccessControl
from ticketing.services.support import AuditService, NotificationService


class RegistrationService:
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
        self.ticket_types = TicketTypeRepository(database)
        self.registrations = RegistrationRepository(database)
        self.check_in_tickets = CheckInTicketRepository(database)
        self.staff = EventStaffRepository(database)
        self.notifications = NotificationService(database, clock)
        self.audit = AuditService(database, clock)

    def register(self, actor_id: int, ticket_type_id: int) -> Registration:
        try:
            with self.database.transaction(immediate=True):
                return self._register(actor_id, ticket_type_id)
        except TicketingError as error:
            self.audit.record(
                actor_id,
                "REGISTER_EVENT",
                "TICKET_TYPE",
                ticket_type_id,
                str(error),
                AuditResult.FAILURE,
            )
            raise

    def cancel(self, actor_id: int, registration_id: int) -> Registration:
        try:
            with self.database.transaction(immediate=True):
                return self._cancel(actor_id, registration_id)
        except TicketingError as error:
            self.audit.record(
                actor_id,
                "CANCEL_REGISTRATION",
                "REGISTRATION",
                registration_id,
                str(error),
                AuditResult.FAILURE,
            )
            raise

    def list_for_user(self, actor_id: int) -> list[Registration]:
        self.access.get_active_user(actor_id)
        return self.registrations.list_for_user(actor_id)

    def _register(self, actor_id: int, ticket_type_id: int) -> Registration:
        actor = self.access.require_role(actor_id, Role.PARTICIPANT)
        ticket_type = self.ticket_types.get_by_id(ticket_type_id)
        if ticket_type is None:
            raise NotFoundError("票种不存在")
        session = self.sessions.get_by_id(ticket_type.session_id)
        if session is None:
            raise NotFoundError("活动场次不存在")
        event = self.events.get_by_id(ticket_type.event_id)
        if event is None:
            raise NotFoundError("活动不存在")
        self._validate_participant(actor_id, event, actor.roles)

        now = self.clock()
        if event.status is not EventStatus.PUBLISHED:
            raise ConflictError("活动尚未发布或已停止报名")
        if session.status is not SessionStatus.SCHEDULED:
            raise ConflictError("该场次已取消或结束")
        if now >= session.registration_deadline or now >= session.end_time:
            raise ConflictError("该场次报名已截止")
        if (
            self.registrations.find_current_for_user_session(
                actor_id,
                session.session_id,
            )
            is not None
        ):
            raise ConflictError("你已报名或候补该场次，不能重复报名")

        if self.ticket_types.try_occupy_slot(ticket_type_id):
            registration = self.registrations.create(
                Registration(
                    user_id=actor_id,
                    event_id=event.event_id,
                    session_id=session.session_id,
                    ticket_type_id=ticket_type_id,
                    status=RegistrationStatus.CONFIRMED,
                    registered_at=now,
                )
            )
            self._create_check_in_ticket(registration.registration_id, now)
            details = "报名成功"
        else:
            waitlist_count = self.registrations.count_with_status(
                ticket_type_id,
                RegistrationStatus.WAITLISTED,
            )
            waitlist_limit = ticket_type.capacity // 2
            if waitlist_count >= waitlist_limit:
                raise ConflictError("活动名额和候补名额均已满")
            registration = self.registrations.create(
                Registration(
                    user_id=actor_id,
                    event_id=event.event_id,
                    session_id=session.session_id,
                    ticket_type_id=ticket_type_id,
                    status=RegistrationStatus.WAITLISTED,
                    queue_position=self.registrations.next_queue_position(
                        ticket_type_id
                    ),
                    registered_at=now,
                )
            )
            details = f"加入候补队列，位置：{registration.queue_position}"

        self.audit.record(
            actor_id,
            "REGISTER_EVENT",
            "REGISTRATION",
            registration.registration_id,
            details,
        )
        return registration

    def _cancel(self, actor_id: int, registration_id: int) -> Registration:
        self.access.get_active_user(actor_id)
        registration = self.registrations.get_by_id(registration_id)
        if registration is None or registration.user_id != actor_id:
            raise NotFoundError("报名记录不存在或不属于当前用户")
        if registration.status not in (
            RegistrationStatus.CONFIRMED,
            RegistrationStatus.WAITLISTED,
        ):
            raise ConflictError("当前报名状态不能取消")

        cancelled = replace(
            registration,
            status=RegistrationStatus.CANCELLED,
            queue_position=None,
        )
        self.registrations.update(cancelled)
        promoted: Registration | None = None
        if registration.status is RegistrationStatus.CONFIRMED:
            waitlisted = self.registrations.list_waitlisted(registration.ticket_type_id)
            if waitlisted:
                promoted = replace(
                    waitlisted[0],
                    status=RegistrationStatus.CONFIRMED,
                    queue_position=None,
                )
                self.registrations.update(promoted)
                self._create_check_in_ticket(
                    promoted.registration_id,
                    self.clock(),
                )
            else:
                self.ticket_types.release_slot(registration.ticket_type_id)

        self._reindex_waitlist(registration.ticket_type_id)
        if promoted is not None:
            event = self.events.get_by_id(registration.event_id)
            title = event.title if event else "活动"
            self.notifications.send(
                promoted.user_id,
                NotificationType.REGISTRATION_PROMOTED,
                f"你已递补成功，获得活动《{title}》的报名名额",
                str(registration.event_id),
            )
        self.audit.record(
            actor_id,
            "CANCEL_REGISTRATION",
            "REGISTRATION",
            registration_id,
            "取消报名，队首候补已递补" if promoted else "取消报名或候补",
        )
        return cancelled

    def _validate_participant(
        self,
        actor_id: int,
        event: Event,
        roles: tuple[Role, ...],
    ) -> None:
        if Role.ADMIN in roles:
            raise PermissionDeniedError("管理员不能报名活动")
        if event.organizer_id == actor_id:
            raise PermissionDeniedError("组织者不能报名自己组织的活动")
        if self.staff.is_assigned(event.event_id, actor_id):
            raise PermissionDeniedError("检票人员不能报名自己负责的活动")

    def _create_check_in_ticket(self, registration_id: int, now: datetime) -> None:
        self.check_in_tickets.create(
            CheckInTicket(registration_id=registration_id, generated_at=now)
        )

    def _reindex_waitlist(self, ticket_type_id: int) -> None:
        for position, registration in enumerate(
            self.registrations.list_waitlisted(ticket_type_id),
            start=1,
        ):
            if registration.queue_position != position:
                self.registrations.update(
                    replace(registration, queue_position=position)
                )
