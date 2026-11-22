import sqlite3
from dataclasses import replace
from datetime import datetime

from ticketing.database import Database
from ticketing.models.entities import Category, Event, TicketType
from ticketing.models.enums import EventStatus


class CategoryRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, category: Category) -> Category:
        cursor = self.database.connection.execute(
            "INSERT INTO categories (name, enabled) VALUES (?, ?)",
            (category.name, int(category.enabled)),
        )
        return replace(category, category_id=int(cursor.lastrowid))

    def get_by_id(self, category_id: int) -> Category | None:
        row = self.database.connection.execute(
            "SELECT * FROM categories WHERE category_id = ?",
            (category_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def list_all(self, *, enabled_only: bool = False) -> list[Category]:
        query = "SELECT * FROM categories"
        if enabled_only:
            query += " WHERE enabled = 1"
        query += " ORDER BY name"
        rows = self.database.connection.execute(query).fetchall()
        return [self._from_row(row) for row in rows]

    def update_name(self, category_id: int, name: str) -> bool:
        cursor = self.database.connection.execute(
            "UPDATE categories SET name = ? WHERE category_id = ?",
            (name, category_id),
        )
        return cursor.rowcount > 0

    def set_enabled(self, category_id: int, enabled: bool) -> bool:
        cursor = self.database.connection.execute(
            "UPDATE categories SET enabled = ? WHERE category_id = ?",
            (int(enabled), category_id),
        )
        return cursor.rowcount > 0

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Category:
        return Category(
            category_id=row["category_id"],
            name=row["name"],
            enabled=bool(row["enabled"]),
        )


class EventRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, event: Event) -> Event:
        cursor = self.database.connection.execute(
            """
            INSERT INTO events (
                organizer_id, category_id, title, start_time, end_time,
                location, registration_deadline, description, contact,
                status, created_at, updated_at, review_comment
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.organizer_id,
                event.category_id,
                event.title,
                event.start_time.isoformat(),
                event.end_time.isoformat(),
                event.location,
                event.registration_deadline.isoformat(),
                event.description,
                event.contact,
                event.status.value,
                event.created_at.isoformat(),
                event.updated_at.isoformat(),
                event.review_comment,
            ),
        )
        return replace(event, event_id=int(cursor.lastrowid))

    def get_by_id(self, event_id: int) -> Event | None:
        row = self.database.connection.execute(
            "SELECT * FROM events WHERE event_id = ?",
            (event_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def list_all(self) -> list[Event]:
        rows = self.database.connection.execute(
            "SELECT * FROM events ORDER BY start_time, event_id"
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def list_by_organizer(self, organizer_id: int) -> list[Event]:
        rows = self.database.connection.execute(
            """
            SELECT * FROM events
            WHERE organizer_id = ? ORDER BY start_time, event_id
            """,
            (organizer_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def list_by_status(self, status: EventStatus) -> list[Event]:
        rows = self.database.connection.execute(
            "SELECT * FROM events WHERE status = ? ORDER BY start_time, event_id",
            (status.value,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def update(self, event: Event) -> None:
        if event.event_id is None:
            raise ValueError("Event ID is required")
        cursor = self.database.connection.execute(
            """
            UPDATE events SET
                category_id = ?, title = ?, start_time = ?, end_time = ?,
                location = ?, registration_deadline = ?, description = ?,
                contact = ?, status = ?, updated_at = ?, review_comment = ?
            WHERE event_id = ?
            """,
            (
                event.category_id,
                event.title,
                event.start_time.isoformat(),
                event.end_time.isoformat(),
                event.location,
                event.registration_deadline.isoformat(),
                event.description,
                event.contact,
                event.status.value,
                event.updated_at.isoformat(),
                event.review_comment,
                event.event_id,
            ),
        )
        if cursor.rowcount == 0:
            raise LookupError("Event not found")

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Event:
        return Event(
            event_id=row["event_id"],
            organizer_id=row["organizer_id"],
            category_id=row["category_id"],
            title=row["title"],
            start_time=datetime.fromisoformat(row["start_time"]),
            end_time=datetime.fromisoformat(row["end_time"]),
            location=row["location"],
            registration_deadline=datetime.fromisoformat(row["registration_deadline"]),
            description=row["description"],
            contact=row["contact"],
            status=EventStatus(row["status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            review_comment=row["review_comment"],
        )


class TicketTypeRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, ticket_type: TicketType) -> TicketType:
        cursor = self.database.connection.execute(
            """
            INSERT INTO ticket_types (event_id, name, capacity, registered_count)
            VALUES (?, ?, ?, ?)
            """,
            (
                ticket_type.event_id,
                ticket_type.name,
                ticket_type.capacity,
                ticket_type.registered_count,
            ),
        )
        return replace(ticket_type, ticket_type_id=int(cursor.lastrowid))

    def get_by_id(self, ticket_type_id: int) -> TicketType | None:
        row = self.database.connection.execute(
            "SELECT * FROM ticket_types WHERE ticket_type_id = ?",
            (ticket_type_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def list_for_event(self, event_id: int) -> list[TicketType]:
        rows = self.database.connection.execute(
            "SELECT * FROM ticket_types WHERE event_id = ? ORDER BY ticket_type_id",
            (event_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def delete_for_event(self, event_id: int) -> None:
        self.database.connection.execute(
            "DELETE FROM ticket_types WHERE event_id = ?",
            (event_id,),
        )

    def try_occupy_slot(self, ticket_type_id: int) -> bool:
        cursor = self.database.connection.execute(
            """
            UPDATE ticket_types
            SET registered_count = registered_count + 1
            WHERE ticket_type_id = ? AND registered_count < capacity
            """,
            (ticket_type_id,),
        )
        return cursor.rowcount == 1

    def release_slot(self, ticket_type_id: int) -> None:
        cursor = self.database.connection.execute(
            """
            UPDATE ticket_types
            SET registered_count = registered_count - 1
            WHERE ticket_type_id = ? AND registered_count > 0
            """,
            (ticket_type_id,),
        )
        if cursor.rowcount != 1:
            raise LookupError("Ticket type not found or has no occupied slots")

    def update(self, ticket_type: TicketType) -> None:
        if ticket_type.ticket_type_id is None:
            raise ValueError("Ticket type ID is required")
        cursor = self.database.connection.execute(
            """
            UPDATE ticket_types SET
                name = ?, capacity = ?, registered_count = ?
            WHERE ticket_type_id = ?
            """,
            (
                ticket_type.name,
                ticket_type.capacity,
                ticket_type.registered_count,
                ticket_type.ticket_type_id,
            ),
        )
        if cursor.rowcount == 0:
            raise LookupError("Ticket type not found")

    @staticmethod
    def _from_row(row: sqlite3.Row) -> TicketType:
        return TicketType(
            ticket_type_id=row["ticket_type_id"],
            event_id=row["event_id"],
            name=row["name"],
            capacity=row["capacity"],
            registered_count=row["registered_count"],
        )


class EventStaffRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def assign(self, event_id: int, user_id: int) -> None:
        self.database.connection.execute(
            "INSERT OR IGNORE INTO event_staff (event_id, user_id) VALUES (?, ?)",
            (event_id, user_id),
        )

    def remove(self, event_id: int, user_id: int) -> bool:
        cursor = self.database.connection.execute(
            "DELETE FROM event_staff WHERE event_id = ? AND user_id = ?",
            (event_id, user_id),
        )
        return cursor.rowcount > 0

    def is_assigned(self, event_id: int, user_id: int) -> bool:
        row = self.database.connection.execute(
            "SELECT 1 FROM event_staff WHERE event_id = ? AND user_id = ?",
            (event_id, user_id),
        ).fetchone()
        return row is not None

    def list_user_ids(self, event_id: int) -> list[int]:
        rows = self.database.connection.execute(
            "SELECT user_id FROM event_staff WHERE event_id = ? ORDER BY user_id",
            (event_id,),
        ).fetchall()
        return [row["user_id"] for row in rows]

    def list_event_ids(self, user_id: int) -> list[int]:
        rows = self.database.connection.execute(
            "SELECT event_id FROM event_staff WHERE user_id = ? ORDER BY event_id",
            (user_id,),
        ).fetchall()
        return [row["event_id"] for row in rows]
