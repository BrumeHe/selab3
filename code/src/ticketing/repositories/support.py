import sqlite3
from dataclasses import replace
from datetime import datetime

from ticketing.database import Database
from ticketing.models.entities import AuditLog, Notification
from ticketing.models.enums import AuditResult, NotificationType


class NotificationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, notification: Notification) -> Notification:
        cursor = self.database.connection.execute(
            """
            INSERT INTO notifications (
                user_id, type, content, event_key, read_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                notification.user_id,
                notification.type.value,
                notification.content,
                notification.event_key,
                int(notification.read_status),
                notification.created_at.isoformat(),
            ),
        )
        return replace(notification, notification_id=int(cursor.lastrowid))

    def get_by_id(self, notification_id: int) -> Notification | None:
        row = self.database.connection.execute(
            "SELECT * FROM notifications WHERE notification_id = ?",
            (notification_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def list_for_user(
        self,
        user_id: int,
        *,
        unread_only: bool = False,
    ) -> list[Notification]:
        query = "SELECT * FROM notifications WHERE user_id = ?"
        if unread_only:
            query += " AND read_status = 0"
        query += " ORDER BY notification_id DESC"
        rows = self.database.connection.execute(query, (user_id,)).fetchall()
        return [self._from_row(row) for row in rows]

    def count_unread(self, user_id: int) -> int:
        row = self.database.connection.execute(
            """
            SELECT COUNT(*) AS amount FROM notifications
            WHERE user_id = ? AND read_status = 0
            """,
            (user_id,),
        ).fetchone()
        return int(row["amount"])

    def mark_read(self, notification_id: int, user_id: int) -> bool:
        cursor = self.database.connection.execute(
            """
            UPDATE notifications SET read_status = 1
            WHERE notification_id = ? AND user_id = ?
            """,
            (notification_id, user_id),
        )
        return cursor.rowcount > 0

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Notification:
        return Notification(
            notification_id=row["notification_id"],
            user_id=row["user_id"],
            type=NotificationType(row["type"]),
            content=row["content"],
            event_key=row["event_key"],
            read_status=bool(row["read_status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )


class AuditLogRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, log: AuditLog) -> AuditLog:
        cursor = self.database.connection.execute(
            """
            INSERT INTO audit_logs (
                actor_id, action, entity_type, entity_id,
                result, details, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log.actor_id,
                log.action,
                log.entity_type,
                log.entity_id,
                log.result.value,
                log.details,
                log.created_at.isoformat(),
            ),
        )
        return replace(log, log_id=int(cursor.lastrowid))

    def list_recent(
        self,
        *,
        limit: int = 500,
        actor_id: int | None = None,
        action: str | None = None,
    ) -> list[AuditLog]:
        clauses: list[str] = []
        parameters: list[object] = []
        if actor_id is not None:
            clauses.append("actor_id = ?")
            parameters.append(actor_id)
        if action is not None:
            clauses.append("action = ?")
            parameters.append(action)
        query = "SELECT * FROM audit_logs"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY log_id DESC LIMIT ?"
        parameters.append(limit)
        rows = self.database.connection.execute(query, parameters).fetchall()
        return [self._from_row(row) for row in rows]

    @staticmethod
    def _from_row(row: sqlite3.Row) -> AuditLog:
        return AuditLog(
            log_id=row["log_id"],
            actor_id=row["actor_id"],
            action=row["action"],
            entity_type=row["entity_type"],
            entity_id=row["entity_id"],
            result=AuditResult(row["result"]),
            details=row["details"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )


class SettingsRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def get(self, key: str) -> str | None:
        row = self.database.connection.execute(
            "SELECT value FROM settings WHERE key = ?",
            (key,),
        ).fetchone()
        return str(row["value"]) if row else None

    def set(self, key: str, value: str) -> None:
        self.database.connection.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
