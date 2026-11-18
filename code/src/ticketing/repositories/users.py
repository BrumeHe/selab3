import sqlite3
from dataclasses import replace
from datetime import datetime

from ticketing.database import Database
from ticketing.models.entities import OrganizerApplication, User
from ticketing.models.enums import AccountStatus, ApplicationStatus, Role


class UserRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, user: User) -> User:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                INSERT INTO users (
                    student_id, username, password_hash, name,
                    account_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user.student_id,
                    user.username,
                    user.password_hash,
                    user.name,
                    user.account_status.value,
                    user.created_at.isoformat(),
                ),
            )
            user_id = int(cursor.lastrowid)
            for role in user.roles:
                connection.execute(
                    "INSERT INTO user_roles (user_id, role) VALUES (?, ?)",
                    (user_id, role.value),
                )
        return replace(
            user,
            user_id=user_id,
            roles=tuple(sorted(user.roles)),
        )

    def get_by_id(self, user_id: int) -> User | None:
        row = self.database.connection.execute(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return self._from_row(self.database.connection, row) if row else None

    def get_by_student_id(self, student_id: str) -> User | None:
        row = self.database.connection.execute(
            "SELECT * FROM users WHERE student_id = ?",
            (student_id,),
        ).fetchone()
        return self._from_row(self.database.connection, row) if row else None

    def get_by_username(self, username: str) -> User | None:
        row = self.database.connection.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        return self._from_row(self.database.connection, row) if row else None

    def list_all(self) -> list[User]:
        rows = self.database.connection.execute(
            "SELECT * FROM users ORDER BY user_id"
        ).fetchall()
        return [self._from_row(self.database.connection, row) for row in rows]

    def update_account_status(self, user_id: int, status: AccountStatus) -> bool:
        cursor = self.database.connection.execute(
            "UPDATE users SET account_status = ? WHERE user_id = ?",
            (status.value, user_id),
        )
        return cursor.rowcount > 0

    def update_password_hash(self, user_id: int, password_hash: str) -> bool:
        cursor = self.database.connection.execute(
            "UPDATE users SET password_hash = ? WHERE user_id = ?",
            (password_hash, user_id),
        )
        return cursor.rowcount > 0

    def add_role(self, user_id: int, role: Role) -> None:
        self.database.connection.execute(
            "INSERT OR IGNORE INTO user_roles (user_id, role) VALUES (?, ?)",
            (user_id, role.value),
        )

    @staticmethod
    def _from_row(connection: sqlite3.Connection, row: sqlite3.Row) -> User:
        roles = connection.execute(
            "SELECT role FROM user_roles WHERE user_id = ? ORDER BY role",
            (row["user_id"],),
        ).fetchall()
        return User(
            user_id=row["user_id"],
            student_id=row["student_id"],
            username=row["username"],
            password_hash=row["password_hash"],
            name=row["name"],
            account_status=AccountStatus(row["account_status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            roles=tuple(Role(role["role"]) for role in roles),
        )


class OrganizerApplicationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, application: OrganizerApplication) -> OrganizerApplication:
        cursor = self.database.connection.execute(
            """
            INSERT INTO organizer_applications (
                user_id, material, status, submitted_at
            ) VALUES (?, ?, ?, ?)
            """,
            (
                application.user_id,
                application.material,
                application.status.value,
                application.submitted_at.isoformat(),
            ),
        )
        return replace(application, application_id=int(cursor.lastrowid))

    def get_by_id(self, application_id: int) -> OrganizerApplication | None:
        row = self.database.connection.execute(
            "SELECT * FROM organizer_applications WHERE application_id = ?",
            (application_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def get_pending_for_user(self, user_id: int) -> OrganizerApplication | None:
        row = self.database.connection.execute(
            """
            SELECT * FROM organizer_applications
            WHERE user_id = ? AND status = 'PENDING'
            """,
            (user_id,),
        ).fetchone()
        return self._from_row(row) if row else None

    def list_for_user(self, user_id: int) -> list[OrganizerApplication]:
        rows = self.database.connection.execute(
            """
            SELECT * FROM organizer_applications
            WHERE user_id = ? ORDER BY application_id DESC
            """,
            (user_id,),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def list_pending(self) -> list[OrganizerApplication]:
        rows = self.database.connection.execute(
            """
            SELECT * FROM organizer_applications
            WHERE status = 'PENDING' ORDER BY application_id
            """
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def update(self, application: OrganizerApplication) -> None:
        if application.application_id is None:
            raise ValueError("Application ID is required")
        cursor = self.database.connection.execute(
            """
            UPDATE organizer_applications SET
                material = ?, status = ?, submitted_at = ?, reviewed_at = ?,
                reviewer_id = ?, review_comment = ?
            WHERE application_id = ?
            """,
            (
                application.material,
                application.status.value,
                application.submitted_at.isoformat(),
                application.reviewed_at.isoformat()
                if application.reviewed_at
                else None,
                application.reviewer_id,
                application.review_comment,
                application.application_id,
            ),
        )
        if cursor.rowcount == 0:
            raise LookupError("Organizer application not found")

    @staticmethod
    def _from_row(row: sqlite3.Row) -> OrganizerApplication:
        return OrganizerApplication(
            application_id=row["application_id"],
            user_id=row["user_id"],
            material=row["material"],
            status=ApplicationStatus(row["status"]),
            submitted_at=datetime.fromisoformat(row["submitted_at"]),
            reviewed_at=datetime.fromisoformat(row["reviewed_at"])
            if row["reviewed_at"]
            else None,
            reviewer_id=row["reviewer_id"],
            review_comment=row["review_comment"],
        )
