import sqlite3
from dataclasses import replace
from datetime import datetime

from ticketing.database import Database
from ticketing.models.entities import CheckInTicket, Registration
from ticketing.models.enums import RegistrationStatus


class RegistrationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, registration: Registration) -> Registration:
        session_id = registration.session_id
        if session_id is None:
            row = self.database.connection.execute(
                "SELECT session_id FROM ticket_types WHERE ticket_type_id = ?",
                (registration.ticket_type_id,),
            ).fetchone()
            if row is None:
                raise LookupError("Ticket type not found")
            session_id = int(row["session_id"])
        cursor = self.database.connection.execute(
            """
            INSERT INTO registrations (
                user_id, event_id, session_id, ticket_type_id, status,
                queue_position, registered_at, checked_in_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                registration.user_id,
                registration.event_id,
                session_id,
                registration.ticket_type_id,
                registration.status.value,
                registration.queue_position,
                registration.registered_at.isoformat(),
                registration.checked_in_at.isoformat()
                if registration.checked_in_at
                else None,
            ),
        )
        return replace(
            registration,
            session_id=session_id,
            registration_id=int(cursor.lastrowid),
        )

    def get_by_id(self, registration_id: int) -> Registration | None:
        row = self.database.connection.execute(
            "SELECT * FROM registrations WHERE registration_id = ?",
            (registration_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def find_current_for_user_event(
        self,
        user_id: int,
        event_id: int,
    ) -> Registration | None:
        row = self.database.connection.execute(
            """
            SELECT * FROM registrations
            WHERE user_id = ? AND event_id = ?
              AND status IN ('CONFIRMED', 'WAITLISTED', 'CHECKED_IN', 'ABSENT')
            ORDER BY registration_id DESC LIMIT 1
            """,
            (user_id, event_id),
        ).fetchone()
        return self._from_row(row) if row else None

    def find_current_for_user_session(
        self,
        user_id: int,
        session_id: int,
    ) -> Registration | None:
        row = self.database.connection.execute(
            """
            SELECT * FROM registrations
            WHERE user_id = ? AND session_id = ?
              AND status IN ('CONFIRMED', 'WAITLISTED', 'CHECKED_IN', 'ABSENT')
            ORDER BY registration_id DESC LIMIT 1
            """,
            (user_id, session_id),
        ).fetchone()
        return self._from_row(row) if row else None

    def list_for_user(self, user_id: int) -> list[Registration]:
        rows = self.database.connection.execute(
            """
            SELECT * FROM registrations
            WHERE user_id = ? ORDER BY registration_id DESC
            """,
            (user_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def list_for_event(self, event_id: int) -> list[Registration]:
        rows = self.database.connection.execute(
            "SELECT * FROM registrations WHERE event_id = ? ORDER BY registration_id",
            (event_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def list_for_session(self, session_id: int) -> list[Registration]:
        rows = self.database.connection.execute(
            """
            SELECT * FROM registrations
            WHERE session_id = ? ORDER BY registration_id
            """,
            (session_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def list_waitlisted(self, ticket_type_id: int) -> list[Registration]:
        rows = self.database.connection.execute(
            """
            SELECT * FROM registrations
            WHERE ticket_type_id = ? AND status = 'WAITLISTED'
            ORDER BY queue_position, registration_id
            """,
            (ticket_type_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def next_queue_position(self, ticket_type_id: int) -> int:
        row = self.database.connection.execute(
            """
            SELECT COALESCE(MAX(queue_position), 0) + 1 AS position
            FROM registrations
            WHERE ticket_type_id = ? AND status = 'WAITLISTED'
            """,
            (ticket_type_id,),
        ).fetchone()
        return int(row["position"])

    def count_with_status(
        self,
        ticket_type_id: int,
        status: RegistrationStatus,
    ) -> int:
        row = self.database.connection.execute(
            """
            SELECT COUNT(*) AS amount FROM registrations
            WHERE ticket_type_id = ? AND status = ?
            """,
            (ticket_type_id, status.value),
        ).fetchone()
        return int(row["amount"])

    def update(self, registration: Registration) -> None:
        if registration.registration_id is None:
            raise ValueError("Registration ID is required")
        cursor = self.database.connection.execute(
            """
            UPDATE registrations SET
                status = ?, queue_position = ?, checked_in_at = ?
            WHERE registration_id = ?
            """,
            (
                registration.status.value,
                registration.queue_position,
                registration.checked_in_at.isoformat()
                if registration.checked_in_at
                else None,
                registration.registration_id,
            ),
        )
        if cursor.rowcount == 0:
            raise LookupError("Registration not found")

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Registration:
        return Registration(
            registration_id=row["registration_id"],
            user_id=row["user_id"],
            event_id=row["event_id"],
            session_id=row["session_id"],
            ticket_type_id=row["ticket_type_id"],
            status=RegistrationStatus(row["status"]),
            queue_position=row["queue_position"],
            registered_at=datetime.fromisoformat(row["registered_at"]),
            checked_in_at=datetime.fromisoformat(row["checked_in_at"])
            if row["checked_in_at"]
            else None,
        )


class CheckInTicketRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, ticket: CheckInTicket) -> CheckInTicket:
        cursor = self.database.connection.execute(
            """
            INSERT INTO check_in_tickets (registration_id, generated_at, redeemed_at)
            VALUES (?, ?, ?)
            """,
            (
                ticket.registration_id,
                ticket.generated_at.isoformat(),
                ticket.redeemed_at.isoformat() if ticket.redeemed_at else None,
            ),
        )
        return replace(ticket, ticket_id=int(cursor.lastrowid))

    def get_by_id(self, ticket_id: int) -> CheckInTicket | None:
        row = self.database.connection.execute(
            "SELECT * FROM check_in_tickets WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def get_by_registration_id(self, registration_id: int) -> CheckInTicket | None:
        row = self.database.connection.execute(
            "SELECT * FROM check_in_tickets WHERE registration_id = ?",
            (registration_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def update(self, ticket: CheckInTicket) -> None:
        if ticket.ticket_id is None:
            raise ValueError("Ticket ID is required")
        cursor = self.database.connection.execute(
            """
            UPDATE check_in_tickets SET redeemed_at = ?
            WHERE ticket_id = ?
            """,
            (
                ticket.redeemed_at.isoformat() if ticket.redeemed_at else None,
                ticket.ticket_id,
            ),
        )
        if cursor.rowcount == 0:
            raise LookupError("Check-in ticket not found")

    @staticmethod
    def _from_row(row: sqlite3.Row) -> CheckInTicket:
        return CheckInTicket(
            ticket_id=row["ticket_id"],
            registration_id=row["registration_id"],
            generated_at=datetime.fromisoformat(row["generated_at"]),
            redeemed_at=datetime.fromisoformat(row["redeemed_at"])
            if row["redeemed_at"]
            else None,
        )
