from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from ticketing.clock import utc_now
from ticketing.database import Database
from ticketing.errors import ConflictError, NotFoundError, ValidationError
from ticketing.models.entities import OrganizerApplication
from ticketing.models.enums import ApplicationStatus, NotificationType, Role
from ticketing.repositories.users import (
    OrganizerApplicationRepository,
    UserRepository,
)
from ticketing.services.access import AccessControl
from ticketing.services.support import AuditService, NotificationService


class OrganizerApplicationService:
    def __init__(
        self,
        database: Database,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database = database
        self.clock = clock
        self.access = AccessControl(database)
        self.applications = OrganizerApplicationRepository(database)
        self.users = UserRepository(database)
        self.notifications = NotificationService(database, clock)
        self.audit = AuditService(database, clock)

    def submit(self, actor_id: int, material: str) -> OrganizerApplication:
        user = self.access.require_role(actor_id, Role.PARTICIPANT)
        material = material.strip()
        if not material:
            raise ValidationError("申请材料不能为空")
        if Role.ORGANIZER in user.roles:
            raise ConflictError("当前账号已经具备组织者资质")
        if self.applications.get_pending_for_user(actor_id) is not None:
            raise ConflictError("已有待审核的组织者资质申请")

        application = self.applications.create(
            OrganizerApplication(
                user_id=actor_id,
                material=material,
                status=ApplicationStatus.PENDING,
                submitted_at=self.clock(),
            )
        )
        self.audit.record(
            actor_id,
            "SUBMIT_ORGANIZER_APPLICATION",
            "ORGANIZER_APPLICATION",
            application.application_id,
            "提交组织者资质申请",
        )
        return application

    def list_for_user(self, actor_id: int) -> list[OrganizerApplication]:
        self.access.get_active_user(actor_id)
        return self.applications.list_for_user(actor_id)

    def list_pending(self, actor_id: int) -> list[OrganizerApplication]:
        self.access.require_role(actor_id, Role.ADMIN)
        return self.applications.list_pending()

    def review(
        self,
        actor_id: int,
        application_id: int,
        *,
        approve: bool,
        comment: str,
    ) -> OrganizerApplication:
        self.access.require_role(actor_id, Role.ADMIN)
        application = self.applications.get_by_id(application_id)
        if application is None:
            raise NotFoundError("组织者资质申请不存在")
        if application.status is not ApplicationStatus.PENDING:
            raise ConflictError("该申请已完成审核")
        comment = comment.strip()
        if not approve and not comment:
            raise ValidationError("驳回申请时必须填写原因")

        reviewed = replace(
            application,
            status=ApplicationStatus.APPROVED
            if approve
            else ApplicationStatus.REJECTED,
            reviewed_at=self.clock(),
            reviewer_id=actor_id,
            review_comment=comment,
        )
        with self.database.transaction():
            self.applications.update(reviewed)
            if approve:
                self.users.add_role(application.user_id, Role.ORGANIZER)
            self.notifications.send(
                application.user_id,
                NotificationType.ORGANIZER_APPLICATION,
                "组织者资质申请已审核通过"
                if approve
                else f"组织者资质申请被驳回：{comment}",
            )
            self.audit.record(
                actor_id,
                "REVIEW_ORGANIZER_APPLICATION",
                "ORGANIZER_APPLICATION",
                application_id,
                "审核通过" if approve else "审核驳回",
            )
        return reviewed
