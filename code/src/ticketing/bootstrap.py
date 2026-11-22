import os

from ticketing.clock import utc_now
from ticketing.database import Database
from ticketing.models.entities import Category, User
from ticketing.models.enums import AccountStatus, Role
from ticketing.repositories.events import CategoryRepository
from ticketing.repositories.users import UserRepository
from ticketing.security import hash_password

DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_STUDENT_ID = "ADMIN001"
DEFAULT_ADMIN_PASSWORD = "Admin123!"
DEFAULT_CATEGORIES = ("学术讲座", "文体活动", "志愿服务")


def initialize_application(database: Database) -> None:
    database.initialize()
    users = UserRepository(database)
    if users.get_by_username(DEFAULT_ADMIN_USERNAME) is None:
        users.create(
            User(
                student_id=DEFAULT_ADMIN_STUDENT_ID,
                username=DEFAULT_ADMIN_USERNAME,
                password_hash=hash_password(
                    os.environ.get(
                        "TICKETING_ADMIN_PASSWORD",
                        DEFAULT_ADMIN_PASSWORD,
                    )
                ),
                name="系统管理员",
                account_status=AccountStatus.ACTIVE,
                created_at=utc_now(),
                roles=(Role.ADMIN,),
            )
        )

    categories = CategoryRepository(database)
    if not categories.list_all():
        for name in DEFAULT_CATEGORIES:
            categories.create(Category(name=name, enabled=True))
