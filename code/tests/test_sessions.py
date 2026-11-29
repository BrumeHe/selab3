import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ticketing.database import Database
from ticketing.models.entities import (
    Category,
    Event,
    EventSession,
    Registration,
    TicketType,
    User,
)
from ticketing.models.enums import (
    AccountStatus,
    EventStatus,
    RegistrationStatus,
    Role,
    SessionStatus,
)
from ticketing.repositories.events import (
    CategoryRepository,
    EventRepository,
    EventSessionRepository,
    TicketTypeRepository,
)
from ticketing.repositories.registrations import (
    CheckInTicketRepository,
    RegistrationRepository,
)
from ticketing.repositories.users import UserRepository

NOW = datetime(2026, 5, 1, 8, 0, tzinfo=UTC)


def create_event(database: Database) -> tuple[User, Event]:
    organizer = UserRepository(database).create(
        User(
            student_id="organizer",
            username="organizer",
            password_hash="hash",
            name="Organizer",
            account_status=AccountStatus.ACTIVE,
            created_at=NOW,
            roles=(Role.ORGANIZER,),
        )
    )
    category = CategoryRepository(database).create(
        Category(name="Lecture", enabled=True)
    )
    event = EventRepository(database).create(
        Event(
            organizer_id=organizer.user_id,
            category_id=category.category_id,
            title="Multi-session event",
            start_time=NOW + timedelta(days=2),
            end_time=NOW + timedelta(days=2, hours=2),
            location="Main Hall",
            registration_deadline=NOW + timedelta(days=1),
            description="Description",
            contact="contact@example.com",
            status=EventStatus.PUBLISHED,
            created_at=NOW,
            updated_at=NOW,
        )
    )
    return organizer, event


def test_sessions_scope_tickets_and_active_registration_uniqueness(
    database: Database,
) -> None:
    organizer, event = create_event(database)
    sessions = EventSessionRepository(database)
    default = sessions.list_for_event(event.event_id)[0]
    evening = sessions.create(
        EventSession(
            event_id=event.event_id,
            name="Evening",
            start_time=NOW + timedelta(days=3, hours=8),
            end_time=NOW + timedelta(days=3, hours=10),
            location="Second Hall",
            registration_deadline=NOW + timedelta(days=3),
        )
    )
    tickets = TicketTypeRepository(database)
    morning_ticket = tickets.create(
        TicketType(event_id=event.event_id, name="Standard", capacity=1)
    )
    evening_ticket = tickets.create(
        TicketType(
            event_id=event.event_id,
            session_id=evening.session_id,
            name="Standard",
            capacity=1,
        )
    )

    assert default.status is SessionStatus.SCHEDULED
    assert morning_ticket.session_id == default.session_id
    assert tickets.list_for_session(default.session_id) == [morning_ticket]
    assert tickets.list_for_session(evening.session_id) == [evening_ticket]
    assert len(tickets.list_for_event(event.event_id)) == 2

    participant = UserRepository(database).create(
        User(
            student_id="participant",
            username="participant",
            password_hash="hash",
            name="Participant",
            account_status=AccountStatus.ACTIVE,
            created_at=NOW,
            roles=(Role.PARTICIPANT,),
        )
    )
    registrations = RegistrationRepository(database)
    first = registrations.create(
        Registration(
            user_id=participant.user_id,
            event_id=event.event_id,
            ticket_type_id=morning_ticket.ticket_type_id,
            status=RegistrationStatus.CONFIRMED,
            registered_at=NOW,
        )
    )
    second = registrations.create(
        Registration(
            user_id=participant.user_id,
            event_id=event.event_id,
            ticket_type_id=evening_ticket.ticket_type_id,
            status=RegistrationStatus.CONFIRMED,
            registered_at=NOW,
        )
    )

    assert first.session_id == default.session_id
    assert second.session_id == evening.session_id
    assert (
        registrations.find_current_for_user_session(
            participant.user_id,
            evening.session_id,
        )
        == second
    )
    with pytest.raises(sqlite3.IntegrityError):
        registrations.create(
            Registration(
                user_id=participant.user_id,
                event_id=event.event_id,
                ticket_type_id=morning_ticket.ticket_type_id,
                status=RegistrationStatus.CONFIRMED,
                registered_at=NOW,
            )
        )


def test_cross_event_ticket_and_registration_are_rejected(
    database: Database,
) -> None:
    _, first_event = create_event(database)
    first_session = EventSessionRepository(database).list_for_event(
        first_event.event_id
    )[0]
    other_organizer = UserRepository(database).create(
        User(
            student_id="other",
            username="other",
            password_hash="hash",
            name="Other",
            account_status=AccountStatus.ACTIVE,
            created_at=NOW,
            roles=(Role.ORGANIZER,),
        )
    )
    category = CategoryRepository(database).list_all()[0]
    second_event = EventRepository(database).create(
        Event(
            organizer_id=other_organizer.user_id,
            category_id=category.category_id,
            title="Other event",
            start_time=NOW + timedelta(days=4),
            end_time=NOW + timedelta(days=4, hours=2),
            location="Other Hall",
            registration_deadline=NOW + timedelta(days=3),
            description="Description",
            contact="other@example.com",
            status=EventStatus.DRAFT,
            created_at=NOW,
            updated_at=NOW,
        )
    )

    with pytest.raises(sqlite3.IntegrityError, match="session does not belong"):
        TicketTypeRepository(database).create(
            TicketType(
                event_id=second_event.event_id,
                session_id=first_session.session_id,
                name="Invalid",
                capacity=1,
            )
        )


def test_v1_database_migrates_without_losing_existing_records(
    tmp_path: Path,
) -> None:
    path = tmp_path / "legacy.db"
    legacy = Database(path)
    legacy.connection.executescript(
        """
        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY,
            student_id TEXT UNIQUE,
            username TEXT UNIQUE,
            password_hash TEXT,
            name TEXT,
            account_status TEXT,
            created_at TEXT
        );
        CREATE TABLE events (
            event_id INTEGER PRIMARY KEY,
            organizer_id INTEGER,
            category_id INTEGER,
            title TEXT,
            start_time TEXT,
            end_time TEXT,
            location TEXT,
            registration_deadline TEXT,
            description TEXT,
            contact TEXT,
            status TEXT,
            created_at TEXT,
            updated_at TEXT,
            review_comment TEXT
        );
        CREATE TABLE ticket_types (
            ticket_type_id INTEGER PRIMARY KEY,
            event_id INTEGER,
            name TEXT,
            capacity INTEGER,
            registered_count INTEGER
        );
        CREATE TABLE registrations (
            registration_id INTEGER PRIMARY KEY,
            user_id INTEGER,
            event_id INTEGER,
            ticket_type_id INTEGER,
            status TEXT,
            queue_position INTEGER,
            registered_at TEXT,
            checked_in_at TEXT
        );
        CREATE TABLE check_in_tickets (
            ticket_id INTEGER PRIMARY KEY,
            registration_id INTEGER,
            generated_at TEXT,
            redeemed_at TEXT
        );
        """
    )
    legacy.connection.execute(
        "INSERT INTO users VALUES (1, 'S1', 'legacy', 'hash', 'Legacy', 'ACTIVE', ?)",
        (NOW.isoformat(),),
    )
    legacy.connection.execute(
        """
        INSERT INTO events VALUES (
            1, 1, 1, 'Legacy event', ?, ?, 'Hall', ?, 'Description',
            'Contact', 'PUBLISHED', ?, ?, NULL
        )
        """,
        (
            (NOW + timedelta(days=2)).isoformat(),
            (NOW + timedelta(days=2, hours=2)).isoformat(),
            (NOW + timedelta(days=1)).isoformat(),
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )
    legacy.connection.execute(
        "INSERT INTO ticket_types VALUES (1, 1, 'Standard', 10, 1)"
    )
    legacy.connection.execute(
        "INSERT INTO registrations VALUES (1, 1, 1, 1, 'CHECKED_IN', NULL, ?, ?)",
        (NOW.isoformat(), NOW.isoformat()),
    )
    legacy.connection.execute(
        "INSERT INTO check_in_tickets VALUES (1, 1, ?, ?)",
        (NOW.isoformat(), NOW.isoformat()),
    )
    legacy.connection.execute("PRAGMA user_version = 1")
    legacy.close()

    migrated = Database(path)
    migrated.initialize()
    migrated.initialize()

    assert migrated.connection.execute("PRAGMA user_version").fetchone()[0] == 2
    session = EventSessionRepository(migrated).list_for_event(1)[0]
    ticket = TicketTypeRepository(migrated).get_by_id(1)
    registration = RegistrationRepository(migrated).get_by_id(1)
    ticket_record = CheckInTicketRepository(migrated).get_by_id(1)
    assert session.name == "默认场次"
    assert ticket.session_id == session.session_id
    assert registration.session_id == session.session_id
    assert registration.status is RegistrationStatus.CHECKED_IN
    assert ticket_record.redeemed_at == NOW
    assert migrated.connection.execute("PRAGMA foreign_key_check").fetchall() == []
    migrated.close()
