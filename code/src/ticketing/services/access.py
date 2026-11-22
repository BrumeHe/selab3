from ticketing.database import Database
from ticketing.errors import NotFoundError, PermissionDeniedError
from ticketing.models.entities import User
from ticketing.models.enums import AccountStatus, Role
from ticketing.repositories.users import UserRepository


class AccessControl:
    def __init__(self, database: Database) -> None:
        self.users = UserRepository(database)

    def get_active_user(self, user_id: int) -> User:
        user = self.users.get_by_id(user_id)
        if user is None:
            raise NotFoundError("用户不存在")
        if user.account_status is not AccountStatus.ACTIVE:
            raise PermissionDeniedError("账号已被禁用")
        return user

    def require_role(self, user_id: int, *roles: Role) -> User:
        user = self.get_active_user(user_id)
        if not any(role in user.roles for role in roles):
            raise PermissionDeniedError("当前账号没有执行此操作的权限")
        return user
