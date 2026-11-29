import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import count
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
MIGRATION_V2_PATH = Path(__file__).with_name("migration_v2.sql")
DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[2] / "data" / "ticketing.db"


class Database:
    def __init__(self, path: str | Path = DEFAULT_DATABASE_PATH) -> None:
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(
            path,
            timeout=5.0,
            isolation_level=None,
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.execute("PRAGMA synchronous = NORMAL")
        self._savepoint_ids = count(1)

    @property
    def connection(self) -> sqlite3.Connection:
        return self._connection

    def initialize(self) -> None:
        version = self._connection.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            self._connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        elif version == 1:
            self._migrate_to_v2()
        elif version != 2:
            raise RuntimeError(f"不支持的数据库版本：{version}")

    def _migrate_to_v2(self) -> None:
        self._connection.execute("PRAGMA foreign_keys = OFF")
        try:
            self._connection.executescript(
                MIGRATION_V2_PATH.read_text(encoding="utf-8")
            )
        except BaseException:
            if self._connection.in_transaction:
                self._connection.rollback()
            raise
        finally:
            self._connection.execute("PRAGMA foreign_keys = ON")
        violations = self._connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError("数据库迁移后存在外键错误")

    @contextmanager
    def transaction(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        if self._connection.in_transaction:
            savepoint = f"savepoint_{next(self._savepoint_ids)}"
            self._connection.execute(f"SAVEPOINT {savepoint}")
            try:
                yield self._connection
            except BaseException:
                self._connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                self._connection.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise
            else:
                self._connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            return

        self._connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
        try:
            yield self._connection
        except BaseException:
            self._connection.rollback()
            raise
        else:
            self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "Database":
        self.initialize()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
