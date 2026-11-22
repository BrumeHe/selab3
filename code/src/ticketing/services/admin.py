from ticketing.database import Database
from ticketing.errors import ConflictError, NotFoundError
from ticketing.models.entities import User
from ticketing.models.enums import AccountStatus, EventStatus, Role
from ticketing.repositories.users import UserRepository
from ticketing.services.access import AccessControl
from ticketing.services.events import EventService


class AdminService:
    def __init__(self, database: Database, event_service: EventService) -> None:
        self.database = database
        self.event_service = event_service
        self.access = AccessControl(database)
        self.users = UserRepository(database)
        self.audit = event_service.audit

    def list_users(self, actor_id: int) -> list[User]:
        self.access.require_role(actor_id, Role.ADMIN)
        return self.users.list_all()

    def disable_user(self, actor_id: int, target_user_id: int) -> None:
        self.access.require_role(actor_id, Role.ADMIN)
        if actor_id == target_user_id:
            raise ConflictError("管理员不能禁用自己的账号")
        target = self.users.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("用户不存在")
        if target.account_status is AccountStatus.DISABLED:
            raise ConflictError("该账号已被禁用")

        with self.database.transaction(immediate=True):
            self.users.update_account_status(target_user_id, AccountStatus.DISABLED)
            for event in self.event_service.events.list_by_organizer(target_user_id):
                if event.status is EventStatus.PUBLISHED:
                    self.event_service.cancel_event(
                        actor_id,
                        event.event_id,
                        "组织者账号已被管理员禁用",
                    )
            self.audit.record(
                actor_id,
                "DISABLE_USER",
                "USER",
                target_user_id,
                f"禁用账号：{target.username}",
            )
