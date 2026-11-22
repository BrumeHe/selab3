from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.models.entities import Category, Event, OrganizerApplication
from ticketing.models.enums import Role
from ticketing.ui.common import (
    ACCOUNT_STATUS_TEXT,
    format_datetime,
    make_table,
    selected_id,
    set_cell,
    show_error,
    show_info,
)

ROLE_TEXT = {
    Role.PARTICIPANT: "参与者",
    Role.ORGANIZER: "组织者",
    Role.CHECK_IN_STAFF: "检票人员",
    Role.ADMIN: "管理员",
}


class AdminPage(QTabWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.addTab(ApplicationReviewPage(context), "组织者资质审核")
        self.addTab(EventReviewPage(context), "活动审核")
        self.addTab(CategoryAdminPage(context), "分类管理")
        self.addTab(UserAdminPage(context), "用户管理")
        self.addTab(DashboardPage(context), "平台统计与日志")
        self.currentChanged.connect(self.refresh)

    def refresh(self, *_: object) -> None:
        self.currentWidget().refresh()


class ApplicationReviewPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.items: list[OrganizerApplication] = []
        layout = QVBoxLayout(self)
        self.table = make_table(("ID", "学号", "申请人", "材料", "提交时间"))
        layout.addWidget(self.table)
        controls = QHBoxLayout()
        approve = QPushButton("审核通过")
        approve.clicked.connect(lambda: self._review(True))
        reject = QPushButton("驳回")
        reject.clicked.connect(lambda: self._review(False))
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(approve)
        controls.addWidget(reject)
        controls.addWidget(refresh)
        layout.addLayout(controls)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.items = self.context.applications.list_pending(self.context.user_id)
            users = {
                user.user_id: user
                for user in self.context.admin.list_users(self.context.user_id)
            }
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(self.items))
        for row, application in enumerate(self.items):
            user = users[application.user_id]
            values = (
                application.application_id,
                user.student_id,
                user.name,
                application.material,
                format_datetime(application.submitted_at),
            )
            for column, value in enumerate(values):
                set_cell(self.table, row, column, value)
        if self.items:
            self.table.selectRow(0)

    def _review(self, approve: bool) -> None:
        application_id = selected_id(self.table)
        if application_id is None:
            return
        comment, accepted = QInputDialog.getMultiLineText(
            self,
            "审核意见",
            "通过时意见可选，驳回时必须填写原因",
        )
        if not accepted:
            return
        try:
            self.context.applications.review(
                self.context.user_id,
                application_id,
                approve=approve,
                comment=comment,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, "审核已完成")
        self.refresh()


class EventReviewPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.items: list[Event] = []
        layout = QVBoxLayout(self)
        self.table = make_table(("ID", "标题", "组织者 ID", "开始时间", "地点"))
        layout.addWidget(self.table)
        controls = QHBoxLayout()
        approve = QPushButton("审核通过并发布")
        approve.clicked.connect(lambda: self._review(True))
        reject = QPushButton("驳回")
        reject.clicked.connect(lambda: self._review(False))
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(approve)
        controls.addWidget(reject)
        controls.addWidget(refresh)
        layout.addLayout(controls)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.items = self.context.events.list_pending_review(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(self.items))
        for row, event in enumerate(self.items):
            values = (
                event.event_id,
                event.title,
                event.organizer_id,
                format_datetime(event.start_time),
                event.location,
            )
            for column, value in enumerate(values):
                set_cell(self.table, row, column, value)
        if self.items:
            self.table.selectRow(0)

    def _review(self, approve: bool) -> None:
        event_id = selected_id(self.table)
        if event_id is None:
            return
        comment, accepted = QInputDialog.getMultiLineText(
            self,
            "活动审核意见",
            "通过时意见可选，驳回时必须填写原因",
        )
        if not accepted:
            return
        try:
            self.context.events.review_event(
                self.context.user_id,
                event_id,
                approve=approve,
                comment=comment,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, "活动审核已完成")
        self.refresh()


class CategoryAdminPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.items: list[Category] = []
        layout = QVBoxLayout(self)
        self.table = make_table(("ID", "名称", "状态"))
        layout.addWidget(self.table)
        self.name = QLineEdit()
        self.name.setPlaceholderText("分类名称")
        layout.addWidget(self.name)
        controls = QHBoxLayout()
        for text, handler in (
            ("新建", self._create),
            ("重命名选中分类", self._rename),
            ("启用或停用", self._toggle),
            ("刷新", self.refresh),
        ):
            button = QPushButton(text)
            button.clicked.connect(handler)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.refresh()

    def refresh(self) -> None:
        self.items = self.context.categories.list_all()
        self.table.setRowCount(len(self.items))
        for row, category in enumerate(self.items):
            for column, value in enumerate(
                (
                    category.category_id,
                    category.name,
                    "启用" if category.enabled else "停用",
                )
            ):
                set_cell(self.table, row, column, value)
        if self.items:
            self.table.selectRow(0)

    def _selected_category(self) -> Category | None:
        row = self.table.currentRow()
        return self.items[row] if 0 <= row < len(self.items) else None

    def _create(self) -> None:
        try:
            self.context.categories.create(self.context.user_id, self.name.text())
        except TicketingError as error:
            show_error(self, error)
            return
        self.name.clear()
        self.refresh()

    def _rename(self) -> None:
        category = self._selected_category()
        if category is None:
            return
        try:
            self.context.categories.rename(
                self.context.user_id,
                category.category_id,
                self.name.text(),
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.name.clear()
        self.refresh()

    def _toggle(self) -> None:
        category = self._selected_category()
        if category is None:
            return
        try:
            self.context.categories.set_enabled(
                self.context.user_id,
                category.category_id,
                not category.enabled,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.refresh()


class UserAdminPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        layout = QVBoxLayout(self)
        self.table = make_table(("ID", "学号", "用户名", "姓名", "角色", "状态"))
        layout.addWidget(self.table)
        controls = QHBoxLayout()
        disable = QPushButton("禁用选中账号")
        disable.clicked.connect(self._disable)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(disable)
        controls.addWidget(refresh)
        layout.addLayout(controls)
        self.refresh()

    def refresh(self) -> None:
        try:
            users = self.context.admin.list_users(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(users))
        for row, user in enumerate(users):
            roles = "、".join(ROLE_TEXT[role] for role in user.roles)
            values = (
                user.user_id,
                user.student_id,
                user.username,
                user.name,
                roles,
                ACCOUNT_STATUS_TEXT[user.account_status],
            )
            for column, value in enumerate(values):
                set_cell(self.table, row, column, value)
        if users:
            self.table.selectRow(0)

    def _disable(self) -> None:
        user_id = selected_id(self.table)
        if user_id is None:
            return
        answer = QMessageBox.question(
            self, "确认禁用", "禁用后该用户将不能登录，确定吗？"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.context.admin.disable_user(self.context.user_id, user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, "账号已禁用，其已发布活动已按规则处理")
        self.refresh()


class DashboardPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        layout = QVBoxLayout(self)
        self.statistics = QLabel()
        layout.addWidget(self.statistics)
        refresh = QPushButton("刷新统计与日志")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh)
        layout.addWidget(QLabel("最近操作日志"))
        self.log_table = make_table(
            ("ID", "操作者", "操作", "对象", "结果", "详情", "时间")
        )
        layout.addWidget(self.log_table)
        self.refresh()

    def refresh(self) -> None:
        try:
            statistics = self.context.statistics.platform_statistics(
                self.context.user_id
            )
            logs = self.context.statistics.list_logs(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.statistics.setText(
            f"用户：{statistics.user_count}    活动：{statistics.event_count}    "
            f"已发布：{statistics.published_event_count}    "
            f"报名记录：{statistics.registration_count}    "
            f"签到：{statistics.check_in_count}"
        )
        self.log_table.setRowCount(len(logs))
        for row, log in enumerate(logs):
            values = (
                log.log_id,
                log.actor_id or "系统",
                log.action,
                f"{log.entity_type}:{log.entity_id or ''}",
                log.result.value,
                log.details,
                format_datetime(log.created_at),
            )
            for column, value in enumerate(values):
                set_cell(self.log_table, row, column, value)
