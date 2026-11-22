from collections.abc import Callable
from datetime import datetime

from ticketing.clock import utc_now
from ticketing.database import Database
from ticketing.errors import NotFoundError
from ticketing.models.entities import AuditLog, Notification
from ticketing.models.enums import AuditResult, NotificationType
from ticketing.repositories.support import AuditLogRepository, NotificationRepository


class NotificationService:
    def __init__(
        self,
        database: Database,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.notifications = NotificationRepository(database)
        self.clock = clock

    def send(
        self,
        user_id: int,
        notification_type: NotificationType,
        content: str,
        event_key: str | None = None,
    ) -> Notification:
        return self.notifications.create(
            Notification(
                user_id=user_id,
                type=notification_type,
                content=content,
                event_key=event_key,
                created_at=self.clock(),
            )
        )

    def list_for_user(self, user_id: int) -> list[Notification]:
        return self.notifications.list_for_user(user_id)

    def mark_read(self, user_id: int, notification_id: int) -> None:
        if not self.notifications.mark_read(notification_id, user_id):
            raise NotFoundError("通知不存在或不属于当前用户")


class AuditService:
    def __init__(
        self,
        database: Database,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.logs = AuditLogRepository(database)
        self.clock = clock

    def record(
        self,
        actor_id: int | None,
        action: str,
        entity_type: str,
        entity_id: int | str | None,
        details: str,
        result: AuditResult = AuditResult.SUCCESS,
    ) -> AuditLog:
        return self.logs.create(
            AuditLog(
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=str(entity_id) if entity_id is not None else None,
                result=result,
                details=details,
                created_at=self.clock(),
            )
        )
