import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from ticketing.clock import utc_now
from ticketing.database import Database
from ticketing.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from ticketing.models.entities import (
    Category,
    Event,
    EventSession,
    Registration,
    TicketType,
    User,
)
from ticketing.models.enums import (
    EventStatus,
    NotificationType,
    RegistrationStatus,
    Role,
    SessionStatus,
)
from ticketing.repositories.events import (
    CategoryRepository,
    EventRepository,
    EventSessionRepository,
    EventStaffRepository,
    TicketTypeRepository,
)
from ticketing.repositories.registrations import RegistrationRepository
from ticketing.repositories.users import UserRepository
from ticketing.services.access import AccessControl
from ticketing.services.support import AuditService, NotificationService


@dataclass(frozen=True, slots=True)
class TicketTypeInput:
    name: str
    capacity: int


@dataclass(frozen=True, slots=True)
class SessionInput:
    name: str
    start_time: datetime
    end_time: datetime
    location: str
    registration_deadline: datetime
    ticket_types: tuple[TicketTypeInput, ...] = ()


@dataclass(frozen=True, slots=True)
class EventInput:
    category_id: int
    title: str
    start_time: datetime
    end_time: datetime
    location: str
    registration_deadline: datetime
    description: str
    contact: str
    ticket_types: tuple[TicketTypeInput, ...]
    sessions: tuple[SessionInput, ...] = ()


class CategoryService:
    def __init__(self, database: Database) -> None:
        self.access = AccessControl(database)
        self.categories = CategoryRepository(database)

    def create(self, actor_id: int, name: str) -> Category:
        self.access.require_role(actor_id, Role.ADMIN)
        name = name.strip()
        if not name:
            raise ValidationError("分类名称不能为空")
        try:
            return self.categories.create(Category(name=name, enabled=True))
        except sqlite3.IntegrityError as error:
            raise ConflictError("分类名称已存在") from error

    def rename(self, actor_id: int, category_id: int, name: str) -> None:
        self.access.require_role(actor_id, Role.ADMIN)
        name = name.strip()
        if not name:
            raise ValidationError("分类名称不能为空")
        try:
            updated = self.categories.update_name(category_id, name)
        except sqlite3.IntegrityError as error:
            raise ConflictError("分类名称已存在") from error
        if not updated:
            raise NotFoundError("活动分类不存在")

    def set_enabled(self, actor_id: int, category_id: int, enabled: bool) -> None:
        self.access.require_role(actor_id, Role.ADMIN)
        if not self.categories.set_enabled(category_id, enabled):
            raise NotFoundError("活动分类不存在")

    def list_all(self, *, enabled_only: bool = False) -> list[Category]:
        return self.categories.list_all(enabled_only=enabled_only)


class EventService:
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
        self.categories = CategoryRepository(database)
        self.ticket_types = TicketTypeRepository(database)
        self.staff = EventStaffRepository(database)
        self.registrations = RegistrationRepository(database)
        self.users = UserRepository(database)
        self.notifications = NotificationService(database, clock)
        self.audit = AuditService(database, clock)

    def create_event(self, actor_id: int, data: EventInput) -> Event:
        self.access.require_role(actor_id, Role.ORGANIZER)
        data = self._validate_data(data)
        session_inputs = self._session_inputs(data)
        summary = self._event_summary(session_inputs)
        now = self.clock()
        event = Event(
            organizer_id=actor_id,
            category_id=data.category_id,
            title=data.title,
            start_time=summary.start_time,
            end_time=summary.end_time,
            location=summary.location,
            registration_deadline=summary.registration_deadline,
            description=data.description,
            contact=data.contact,
            status=EventStatus.DRAFT,
            created_at=now,
            updated_at=now,
        )
        with self.database.transaction():
            event = self.events.create(event, create_default_session=False)
            self._create_sessions(event.event_id, session_inputs)
            self.audit.record(
                actor_id,
                "CREATE_EVENT",
                "EVENT",
                event.event_id,
                f"创建活动草稿，包含 {len(session_inputs)} 个场次",
            )
        return event

    def update_event(self, actor_id: int, event_id: int, data: EventInput) -> Event:
        event = self._get_owned_event(actor_id, event_id)
        if event.status not in (EventStatus.DRAFT, EventStatus.REJECTED):
            raise ConflictError("只有草稿或已驳回活动可以编辑")
        data = self._validate_data(data)
        session_inputs = self._session_inputs(data)
        summary = self._event_summary(session_inputs)
        updated = replace(
            event,
            category_id=data.category_id,
            title=data.title,
            start_time=summary.start_time,
            end_time=summary.end_time,
            location=summary.location,
            registration_deadline=summary.registration_deadline,
            description=data.description,
            contact=data.contact,
            updated_at=self.clock(),
        )
        with self.database.transaction():
            self.events.update(updated)
            self.sessions.delete_for_event(event_id)
            self._create_sessions(event_id, session_inputs)
            self.audit.record(
                actor_id,
                "UPDATE_EVENT",
                "EVENT",
                event_id,
                "更新活动、场次与票种",
            )
        return updated

    def submit_for_review(self, actor_id: int, event_id: int) -> Event:
        event = self._get_owned_event(actor_id, event_id)
        if event.status not in (EventStatus.DRAFT, EventStatus.REJECTED):
            raise ConflictError("当前活动状态不能提交审核")
        sessions = [
            session
            for session in self.sessions.list_for_event(event_id)
            if session.status is SessionStatus.SCHEDULED
        ]
        if not sessions:
            raise ValidationError("活动至少需要一个有效场次")
        for session in sessions:
            if not self.ticket_types.list_for_session(session.session_id):
                raise ValidationError(f"场次“{session.name}”至少需要一个票种")
        submitted = replace(
            event,
            status=EventStatus.PENDING_REVIEW,
            review_comment=None,
            updated_at=self.clock(),
        )
        self.events.update(submitted)
        self.audit.record(
            actor_id,
            "SUBMIT_EVENT_REVIEW",
            "EVENT",
            event_id,
            f"提交活动审核，包含 {len(sessions)} 个场次",
        )
        return submitted

    def review_event(
        self,
        actor_id: int,
        event_id: int,
        *,
        approve: bool,
        comment: str,
    ) -> Event:
        self.access.require_role(actor_id, Role.ADMIN)
        event = self._get_event(event_id)
        if event.status is not EventStatus.PENDING_REVIEW:
            raise ConflictError("该活动不在待审核状态")
        comment = comment.strip()
        if not approve and not comment:
            raise ValidationError("驳回活动时必须填写原因")
        reviewed = replace(
            event,
            status=EventStatus.PUBLISHED if approve else EventStatus.REJECTED,
            review_comment=comment,
            updated_at=self.clock(),
        )
        with self.database.transaction():
            self.events.update(reviewed)
            self.notifications.send(
                event.organizer_id,
                NotificationType.EVENT_REVIEW,
                f"活动《{event.title}》已审核通过"
                if approve
                else f"活动《{event.title}》被驳回：{comment}",
                str(event_id),
            )
            self.audit.record(
                actor_id,
                "REVIEW_EVENT",
                "EVENT",
                event_id,
                "审核通过" if approve else "审核驳回",
            )
        return reviewed

    def cancel_session(
        self,
        actor_id: int,
        session_id: int,
        reason: str,
    ) -> EventSession:
        actor = self.access.get_active_user(actor_id)
        session = self.get_session(session_id)
        event = self._get_event(session.event_id)
        self._check_event_manager(actor, event)
        if session.status is not SessionStatus.SCHEDULED:
            raise ConflictError("当前场次已取消或结束")
        if event.status in (EventStatus.CANCELLED, EventStatus.ENDED):
            raise ConflictError("活动已取消或结束")
        reason = reason.strip()
        if not reason:
            raise ValidationError("取消场次必须填写原因")

        cancelled = replace(session, status=SessionStatus.CANCELLED)
        with self.database.transaction(immediate=True):
            self.sessions.update(cancelled)
            if event.status is EventStatus.PUBLISHED:
                self._cancel_registrations(
                    self.registrations.list_for_session(session_id),
                    event.title,
                    session.name,
                )
                remaining = self.sessions.list_for_event(event.event_id)
                if all(item.status is SessionStatus.CANCELLED for item in remaining):
                    self.events.update(
                        replace(
                            event,
                            status=EventStatus.CANCELLED,
                            review_comment=reason,
                            updated_at=self.clock(),
                        )
                    )
            self.audit.record(
                actor_id,
                "CANCEL_SESSION",
                "SESSION",
                session_id,
                reason,
            )
        return cancelled

    def cancel_event(self, actor_id: int, event_id: int, reason: str) -> Event:
        actor = self.access.get_active_user(actor_id)
        event = self._get_event(event_id)
        is_admin = Role.ADMIN in actor.roles
        is_owner = Role.ORGANIZER in actor.roles and event.organizer_id == actor_id
        if not is_admin and not is_owner:
            raise PermissionDeniedError("只能取消自己组织的活动")
        if is_admin and not is_owner and event.status is EventStatus.DRAFT:
            raise PermissionDeniedError("管理员不能处置他人的活动草稿")
        if event.status not in (
            EventStatus.DRAFT,
            EventStatus.PENDING_REVIEW,
            EventStatus.PUBLISHED,
        ):
            raise ConflictError("当前活动状态不能取消")
        reason = reason.strip()
        if not reason:
            raise ValidationError("取消活动必须填写原因")

        cancelled = replace(
            event,
            status=EventStatus.CANCELLED,
            review_comment=reason,
            updated_at=self.clock(),
        )
        with self.database.transaction(immediate=True):
            self.events.update(cancelled)
            for session in self.sessions.list_for_event(event_id):
                if session.status is SessionStatus.SCHEDULED:
                    self.sessions.update(
                        replace(session, status=SessionStatus.CANCELLED)
                    )
            if event.status is EventStatus.PUBLISHED:
                self._cancel_registrations(
                    self.registrations.list_for_event(event_id),
                    event.title,
                )
            self.audit.record(
                actor_id,
                "CANCEL_EVENT",
                "EVENT",
                event_id,
                reason,
            )
        return cancelled

    def end_due_events(self) -> list[Event]:
        now = self.clock()
        ended_events: list[Event] = []
        for session in self.sessions.list_by_status(SessionStatus.SCHEDULED):
            if session.end_time > now:
                continue
            event = self.events.get_by_id(session.event_id)
            if event is None or event.status is not EventStatus.PUBLISHED:
                continue
            with self.database.transaction(immediate=True):
                self.sessions.update(replace(session, status=SessionStatus.ENDED))
                for registration in self.registrations.list_for_session(
                    session.session_id
                ):
                    if registration.status is RegistrationStatus.CONFIRMED:
                        updated = replace(
                            registration,
                            status=RegistrationStatus.ABSENT,
                        )
                    elif registration.status is RegistrationStatus.WAITLISTED:
                        updated = replace(
                            registration,
                            status=RegistrationStatus.CANCELLED,
                            queue_position=None,
                        )
                    else:
                        continue
                    self.registrations.update(updated)
                self.audit.record(
                    None,
                    "END_SESSION",
                    "SESSION",
                    session.session_id,
                    "场次到达结束时间，自动结束",
                )
                all_sessions = self.sessions.list_for_event(event.event_id)
                if all(
                    item.status in (SessionStatus.ENDED, SessionStatus.CANCELLED)
                    for item in all_sessions
                ) and any(item.status is SessionStatus.ENDED for item in all_sessions):
                    ended = replace(
                        event,
                        status=EventStatus.ENDED,
                        updated_at=now,
                    )
                    self.events.update(ended)
                    self.audit.record(
                        None,
                        "END_EVENT",
                        "EVENT",
                        event.event_id,
                        "全部场次已结束或取消，活动自动结束",
                    )
                    ended_events.append(ended)
        return ended_events

    def assign_staff(self, actor_id: int, event_id: int, user_id: int) -> None:
        event = self._get_owned_event(actor_id, event_id)
        if event.status in (EventStatus.CANCELLED, EventStatus.ENDED):
            raise ConflictError("已取消或已结束活动不能分配检票人员")
        self.access.get_active_user(user_id)
        with self.database.transaction():
            self.staff.assign(event_id, user_id)
            self.users.add_role(user_id, Role.CHECK_IN_STAFF)
            self.audit.record(
                actor_id,
                "ASSIGN_EVENT_STAFF",
                "EVENT",
                event_id,
                f"分配检票人员：{user_id}",
            )

    def remove_staff(self, actor_id: int, event_id: int, user_id: int) -> None:
        self._get_owned_event(actor_id, event_id)
        if not self.staff.remove(event_id, user_id):
            raise NotFoundError("该用户不是此活动的检票人员")
        self.audit.record(
            actor_id,
            "REMOVE_EVENT_STAFF",
            "EVENT",
            event_id,
            f"移除检票人员：{user_id}",
        )

    def get_event(self, event_id: int) -> Event:
        return self._get_event(event_id)

    def get_session(self, session_id: int) -> EventSession:
        session = self.sessions.get_by_id(session_id)
        if session is None:
            raise NotFoundError("活动场次不存在")
        return session

    def list_sessions(self, event_id: int) -> list[EventSession]:
        self._get_event(event_id)
        return self.sessions.list_for_event(event_id)

    def list_ticket_types(self, event_id: int) -> list[TicketType]:
        self._get_event(event_id)
        return self.ticket_types.list_for_event(event_id)

    def list_ticket_types_for_session(self, session_id: int) -> list[TicketType]:
        self.get_session(session_id)
        return self.ticket_types.list_for_session(session_id)

    def list_published(self) -> list[Event]:
        return self.events.list_by_status(EventStatus.PUBLISHED)

    def list_pending_review(self, actor_id: int) -> list[Event]:
        self.access.require_role(actor_id, Role.ADMIN)
        return self.events.list_by_status(EventStatus.PENDING_REVIEW)

    def list_own(self, actor_id: int) -> list[Event]:
        self.access.require_role(actor_id, Role.ORGANIZER)
        return self.events.list_by_organizer(actor_id)

    def list_staff(self, actor_id: int, event_id: int) -> list[User]:
        self._get_owned_event(actor_id, event_id)
        return [
            user
            for user_id in self.staff.list_user_ids(event_id)
            if (user := self.users.get_by_id(user_id)) is not None
        ]

    def assign_staff_by_student_id(
        self,
        actor_id: int,
        event_id: int,
        student_id: str,
    ) -> None:
        user = self.users.get_by_student_id(student_id.strip())
        if user is None:
            raise NotFoundError("该学号对应的用户不存在")
        self.assign_staff(actor_id, event_id, user.user_id)

    def _get_event(self, event_id: int) -> Event:
        event = self.events.get_by_id(event_id)
        if event is None:
            raise NotFoundError("活动不存在")
        return event

    def _get_owned_event(self, actor_id: int, event_id: int) -> Event:
        self.access.require_role(actor_id, Role.ORGANIZER)
        event = self._get_event(event_id)
        if event.organizer_id != actor_id:
            raise PermissionDeniedError("只能管理自己组织的活动")
        return event

    @staticmethod
    def _check_event_manager(actor: User, event: Event) -> None:
        is_admin = Role.ADMIN in actor.roles
        is_owner = Role.ORGANIZER in actor.roles and event.organizer_id == actor.user_id
        if not is_admin and not is_owner:
            raise PermissionDeniedError("只能管理自己组织的活动")

    def _validate_data(self, data: EventInput) -> EventInput:
        cleaned = EventInput(
            category_id=data.category_id,
            title=data.title.strip(),
            start_time=data.start_time,
            end_time=data.end_time,
            location=data.location.strip(),
            registration_deadline=data.registration_deadline,
            description=data.description.strip(),
            contact=data.contact.strip(),
            ticket_types=self._clean_tickets(data.ticket_types),
            sessions=tuple(
                self._validate_session(session) for session in data.sessions
            ),
        )
        if not all((cleaned.title, cleaned.description, cleaned.contact)):
            raise ValidationError("活动标题、简介和联系方式不能为空")
        category = self.categories.get_by_id(cleaned.category_id)
        if category is None:
            raise NotFoundError("活动分类不存在")
        if not category.enabled:
            raise ValidationError("已停用分类不能用于活动")
        if not cleaned.sessions:
            self._validate_session(self._legacy_session(cleaned))
        if cleaned.sessions:
            names = [session.name.casefold() for session in cleaned.sessions]
            if len(set(names)) != len(names):
                raise ValidationError("同一活动的场次名称不能重复")
        return cleaned

    def _validate_session(self, session: SessionInput) -> SessionInput:
        cleaned = SessionInput(
            name=session.name.strip(),
            start_time=session.start_time,
            end_time=session.end_time,
            location=session.location.strip(),
            registration_deadline=session.registration_deadline,
            ticket_types=self._clean_tickets(session.ticket_types),
        )
        if not cleaned.name or not cleaned.location:
            raise ValidationError("场次名称和地点不能为空")
        times = (cleaned.start_time, cleaned.end_time, cleaned.registration_deadline)
        if any(value.utcoffset() is None for value in times):
            raise ValidationError("场次时间必须包含时区")
        if cleaned.start_time >= cleaned.end_time:
            raise ValidationError("场次开始时间必须早于结束时间")
        if cleaned.registration_deadline > cleaned.start_time:
            raise ValidationError("报名截止时间不能晚于场次开始时间")
        if not cleaned.ticket_types:
            raise ValidationError(f"场次“{cleaned.name}”至少需要一个票种")
        names = [ticket.name.casefold() for ticket in cleaned.ticket_types]
        if len(set(names)) != len(names):
            raise ValidationError(f"场次“{cleaned.name}”的票种名称不能重复")
        return cleaned

    @staticmethod
    def _clean_tickets(
        tickets: tuple[TicketTypeInput, ...],
    ) -> tuple[TicketTypeInput, ...]:
        cleaned = tuple(
            TicketTypeInput(ticket.name.strip(), ticket.capacity) for ticket in tickets
        )
        if any(not ticket.name for ticket in cleaned):
            raise ValidationError("票种名称不能为空")
        if any(ticket.capacity <= 0 for ticket in cleaned):
            raise ValidationError("票种容量必须为正整数")
        return cleaned

    def _session_inputs(self, data: EventInput) -> tuple[SessionInput, ...]:
        return data.sessions or (self._legacy_session(data),)

    @staticmethod
    def _legacy_session(data: EventInput) -> SessionInput:
        return SessionInput(
            name="默认场次",
            start_time=data.start_time,
            end_time=data.end_time,
            location=data.location,
            registration_deadline=data.registration_deadline,
            ticket_types=data.ticket_types,
        )

    @staticmethod
    def _event_summary(sessions: tuple[SessionInput, ...]) -> SessionInput:
        first = min(sessions, key=lambda session: session.start_time)
        return SessionInput(
            name=first.name,
            start_time=first.start_time,
            end_time=max(session.end_time for session in sessions),
            location=first.location,
            registration_deadline=min(
                session.registration_deadline for session in sessions
            ),
            ticket_types=first.ticket_types,
        )

    def _create_sessions(
        self,
        event_id: int,
        inputs: tuple[SessionInput, ...],
    ) -> None:
        for session_input in inputs:
            session = self.sessions.create(
                EventSession(
                    event_id=event_id,
                    name=session_input.name,
                    start_time=session_input.start_time,
                    end_time=session_input.end_time,
                    location=session_input.location,
                    registration_deadline=session_input.registration_deadline,
                )
            )
            for ticket in session_input.ticket_types:
                self.ticket_types.create(
                    TicketType(
                        event_id=event_id,
                        session_id=session.session_id,
                        name=ticket.name,
                        capacity=ticket.capacity,
                    )
                )

    def _cancel_registrations(
        self,
        registrations: list[Registration],
        event_title: str,
        session_name: str | None = None,
    ) -> None:
        for registration in registrations:
            if registration.status not in (
                RegistrationStatus.CONFIRMED,
                RegistrationStatus.WAITLISTED,
            ):
                continue
            self.registrations.update(
                replace(
                    registration,
                    status=RegistrationStatus.CANCELLED,
                    queue_position=None,
                )
            )
            session_text = f"（{session_name}）" if session_name else ""
            self.notifications.send(
                registration.user_id,
                NotificationType.EVENT_CANCELLED,
                f"活动《{event_title}》{session_text}已取消，你的报名或候补已取消",
                str(registration.event_id),
            )
