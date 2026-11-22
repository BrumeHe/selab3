import sqlite3
from collections.abc import Callable
from datetime import datetime

from ticketing.clock import utc_now
from ticketing.database import Database
from ticketing.errors import AuthenticationError, ConflictError, ValidationError
from ticketing.models.entities import User
from ticketing.models.enums import AccountStatus, AuditResult, Role
from ticketing.repositories.users import UserRepository
from ticketing.security import hash_password, verify_password
from ticketing.services.support import AuditService


class AuthService:
    def __init__(
        self,
        database: Database,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database = database
        self.clock = clock
        self.users = UserRepository(database)
        self.audit = AuditService(database, clock)

    def register(
        self,
        student_id: str,
        username: str,
        password: str,
        name: str,
    ) -> User:
        student_id = student_id.strip()
        username = username.strip()
        name = name.strip()
        if not student_id or not username or not name:
            raise ValidationError("学号、用户名和姓名不能为空")
        if not 8 <= len(password) <= 128:
            raise ValidationError("密码长度必须为 8 至 128 个字符")

        try:
            user = self.users.create(
                User(
                    student_id=student_id,
                    username=username,
                    password_hash=hash_password(password),
                    name=name,
                    account_status=AccountStatus.ACTIVE,
                    created_at=self.clock(),
                    roles=(Role.PARTICIPANT,),
                )
            )
        except sqlite3.IntegrityError as error:
            self.audit.record(
                None,
                "REGISTER",
                "USER",
                None,
                "学号或用户名重复",
                AuditResult.FAILURE,
            )
            raise ConflictError("学号或用户名已存在") from error

        self.audit.record(
            user.user_id,
            "REGISTER",
            "USER",
            user.user_id,
            "用户注册成功",
        )
        return user

    def login(self, username: str, password: str) -> User:
        user = self.users.get_by_username(username.strip())
        if user is None or not verify_password(password, user.password_hash):
            self.audit.record(
                user.user_id if user else None,
                "LOGIN",
                "USER",
                user.user_id if user else None,
                "用户名或密码错误",
                AuditResult.FAILURE,
            )
            raise AuthenticationError("用户名或密码错误")
        if user.account_status is not AccountStatus.ACTIVE:
            self.audit.record(
                user.user_id,
                "LOGIN",
                "USER",
                user.user_id,
                "禁用账号尝试登录",
                AuditResult.FAILURE,
            )
            raise AuthenticationError("账号已被禁用")

        self.audit.record(
            user.user_id,
            "LOGIN",
            "USER",
            user.user_id,
            "登录成功",
        )
        return user
