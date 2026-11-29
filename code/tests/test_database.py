import sqlite3

import pytest

from ticketing.database import Database
from ticketing.repositories.support import SettingsRepository


def test_initialize_creates_expected_schema(database: Database) -> None:
    rows = database.connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    table_names = {row["name"] for row in rows}

    assert {
        "users",
        "roles",
        "user_roles",
        "organizer_applications",
        "categories",
        "events",
        "event_sessions",
        "ticket_types",
        "event_staff",
        "registrations",
        "check_in_tickets",
        "notifications",
        "audit_logs",
        "settings",
    } <= table_names
    assert database.connection.execute("PRAGMA user_version").fetchone()[0] == 2
    assert database.connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_initialize_is_idempotent(database: Database) -> None:
    settings = SettingsRepository(database)
    settings.set("preserved", "value")

    database.initialize()

    assert settings.get("preserved") == "value"
    role_count = database.connection.execute("SELECT COUNT(*) FROM roles").fetchone()[0]
    assert role_count == 4


def test_foreign_keys_reject_invalid_references(database: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        database.connection.execute(
            "INSERT INTO user_roles (user_id, role) VALUES (999, 'PARTICIPANT')"
        )


def test_transaction_rolls_back_after_error(database: Database) -> None:
    settings = SettingsRepository(database)

    with pytest.raises(RuntimeError, match="abort"):
        with database.transaction():
            settings.set("temporary", "value")
            raise RuntimeError("abort")

    assert settings.get("temporary") is None


def test_nested_transaction_uses_savepoint(database: Database) -> None:
    settings = SettingsRepository(database)

    with database.transaction():
        settings.set("outer_before", "kept")
        with pytest.raises(RuntimeError, match="inner"):
            with database.transaction():
                settings.set("inner", "discarded")
                raise RuntimeError("inner")
        settings.set("outer_after", "kept")

    assert settings.get("outer_before") == "kept"
    assert settings.get("inner") is None
    assert settings.get("outer_after") == "kept"
