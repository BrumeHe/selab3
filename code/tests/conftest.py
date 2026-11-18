from collections.abc import Iterator
from pathlib import Path

import pytest

from ticketing.database import Database


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    db = Database(tmp_path / "test.db")
    db.initialize()
    yield db
    db.close()
