from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.models.entities import Category, Event, OrganizerApplication
from ticketing.models.enums import AccountStatus, Role
from ticketing.ui.common import (
    ACCOUNT_STATUS_TEXT,
    format_datetime,
    make_table,
    selected_id,
    set_cell,
    show_error,
    show_info,
)
from ticketing.ui.widgets import Card, MetricCard, PageHeader, StatusBadge

ROLE_TEXT = {
    Role.PARTICIPANT: "参与者",
    Role.ORGANIZER: "组织者",
    Role.CHECK_IN_STAFF: "检票人员",
    Role.ADMIN: "管理员",
}


class AdminPage(QTabWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.addTab(ApplicationReviewPage(context), "资质审核")
        self.addTab(EventReviewPage(context), "活动审核")
        self.addTab(PublishedEventAdminPage(context), "发布与下架")
        self.addTab(CategoryAdminPage(context), "分类管理")
        self.addTab(UserAdminPage(context), "用户与账号")
        self.addTab(DashboardPage(context), "平台统计与日志")
        self.currentChanged.connect(self.refresh)

    def refresh(self, *_: object) -> None:
        self.currentWidget().refresh()


class ApplicationReviewPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.items: list[OrganizerApplication] = []
        self.users = {}
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(PageHeader("组织者资质审核", "查看材料并在同一页面完成审核"))
        splitter = QSplitter()
        list_card = Card()
        list_card.layout.addWidget(QLabel("待审核申请"))
        self.table = make_table(("ID", "学号", "申请人", "提交时间"))
        self.table.currentCellChanged.connect(self._show_detail)
        list_card.layout.addWidget(self.table)
        splitter.addWidget(list_card)

        detail_card = Card()
        detail_card.layout.addWidget(QLabel("申请详情"))
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        detail_card.layout.addWidget(self.detail)
        detail_card.layout.addWidget(QLabel("审核意见"))
        self.comment = QPlainTextEdit()
        self.comment.setPlaceholderText("通过时意见可选，驳回时必须填写原因")
        self.comment.setMaximumHeight(120)
        detail_card.layout.addWidget(self.comment)
        controls = QHBoxLayout()
        approve = QPushButton("通过审核")
        approve.setProperty("variant", "primary")
        approve.clicked.connect(lambda: self._review(True))
        reject = QPushButton("驳回并通知")
        reject.setProperty("variant", "danger")
        reject.clicked.connect(lambda: self._review(False))
        controls.addWidget(reject)
        controls.addWidget(approve)
        detail_card.layout.addLayout(controls)
        splitter.addWidget(detail_card)
        splitter.setSizes([430, 560])
        layout.addWidget(splitter, stretch=1)
        refresh = QPushButton("刷新列表")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh, alignment=Qt.AlignmentFlag.AlignRight)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.items = self.context.applications.list_pending(self.context.user_id)
            self.users = {
                user.user_id: user
                for user in self.context.admin.list_users(self.context.user_id)
            }
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(self.items))
        for row, application in enumerate(self.items):
            user = self.users[application.user_id]
            for column, value in enumerate(
                (
                    application.application_id,
                    user.student_id,
                    user.name,
                    format_datetime(application.submitted_at),
                )
            ):
                set_cell(self.table, row, column, value)
        if self.items:
            self.table.selectRow(0)
            self._show_detail(0, 0)
        else:
            self.detail.setPlainText("当前没有待审核申请")

    def _show_detail(self, row: int, *_: object) -> None:
        if not 0 <= row < len(self.items):
            return
        application = self.items[row]
        user = self.users[application.user_id]
        self.detail.setPlainText(
            f"申请人：{user.name}\n"
            f"学号：{user.student_id}\n"
            f"用户名：{user.username}\n"
            f"提交时间：{format_datetime(application.submitted_at)}\n\n"
            f"申请材料\n{application.material}"
        )

    def _review(self, approve: bool) -> None:
        application_id = selected_id(self.table)
        if application_id is None:
            return
        try:
            self.context.applications.review(
                self.context.user_id,
                application_id,
                approve=approve,
                comment=self.comment.toPlainText(),
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.comment.clear()
        show_info(self, "审核已完成，结果已通知申请人")
        self.refresh()


class EventReviewPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.items: list[Event] = []
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(PageHeader("活动审核", "核对活动信息、票种容量与报名规则"))
        splitter = QSplitter()
        list_card = Card()
        list_card.layout.addWidget(QLabel("待审核活动"))
        self.table = make_table(("ID", "活动", "组织者", "提交时间"))
        self.table.currentCellChanged.connect(self._show_detail)
        list_card.layout.addWidget(self.table)
        splitter.addWidget(list_card)

        detail_card = Card()
        self.detail_title = QLabel("选择活动查看详情")
        self.detail_title.setObjectName("sectionTitle")
        detail_card.layout.addWidget(self.detail_title)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        detail_card.layout.addWidget(self.detail)
        detail_card.layout.addWidget(QLabel("审核意见"))
        self.comment = QPlainTextEdit()
        self.comment.setPlaceholderText("填写驳回原因；审核结果将通知组织者")
        self.comment.setMaximumHeight(120)
        detail_card.layout.addWidget(self.comment)
        controls = QHBoxLayout()
        approve = QPushButton("通过审核并发布")
        approve.setProperty("variant", "primary")
        approve.clicked.connect(lambda: self._review(True))
        reject = QPushButton("驳回并通知")
        reject.setProperty("variant", "danger")
        reject.clicked.connect(lambda: self._review(False))
        controls.addWidget(reject)
        controls.addWidget(approve)
        detail_card.layout.addLayout(controls)
        splitter.addWidget(detail_card)
        splitter.setSizes([430, 560])
        layout.addWidget(splitter, stretch=1)
        refresh = QPushButton("刷新列表")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh, alignment=Qt.AlignmentFlag.AlignRight)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.items = self.context.events.list_pending_review(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(self.items))
        for row, event in enumerate(self.items):
            for column, value in enumerate(
                (
                    event.event_id,
                    event.title,
                    event.organizer_id,
                    format_datetime(event.updated_at),
                )
            ):
                set_cell(self.table, row, column, value)
        if self.items:
            self.table.selectRow(0)
            self._show_detail(0, 0)
        else:
            self.detail_title.setText("暂无待审核活动")
            self.detail.setPlainText("新的活动提交后会出现在这里")

    def _show_detail(self, row: int, *_: object) -> None:
        if not 0 <= row < len(self.items):
            return
        event = self.items[row]
        sessions = self.context.events.list_sessions(event.event_id)
        session_sections = []
        for session in sessions:
            tickets = self.context.events.list_ticket_types_for_session(
                session.session_id
            )
            session_sections.append(
                f"【{session.name}】\n"
                f"时间：{format_datetime(session.start_time)} — "
                f"{format_datetime(session.end_time)}\n"
                f"地点：{session.location}\n"
                f"报名截止：{format_datetime(session.registration_deadline)}\n"
                + "\n".join(
                    f"  {ticket.name}：{ticket.capacity} 人" for ticket in tickets
                )
            )
        self.detail_title.setText(event.title)
        self.detail.setPlainText(
            f"组织者 ID：{event.organizer_id}\n"
            f"联系方式：{event.contact}\n"
            "候补规则：按各场次票种容量的 50% 自动计算\n\n"
            + "\n\n".join(session_sections)
            + f"\n\n活动简介\n{event.description}"
        )

    def _review(self, approve: bool) -> None:
        event_id = selected_id(self.table)
        if event_id is None:
            return
        try:
            self.context.events.review_event(
                self.context.user_id,
                event_id,
                approve=approve,
                comment=self.comment.toPlainText(),
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.comment.clear()
        show_info(self, "活动审核已完成")
        self.refresh()


class PublishedEventAdminPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.events: list[Event] = []
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(
            PageHeader("发布与下架", "强制下架将取消全部场次及相关报名并通知用户")
        )
        card = Card()
        self.table = make_table(("ID", "活动", "组织者 ID", "场次", "开始时间"))
        self.table.currentCellChanged.connect(self._show_detail)
        card.layout.addWidget(self.table)
        self.detail = QLabel("选择已发布活动查看场次")
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        card.layout.addWidget(self.detail)
        controls = QHBoxLayout()
        take_down = QPushButton("强制下架选中活动")
        take_down.setProperty("variant", "danger")
        take_down.clicked.connect(self._take_down)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(take_down)
        controls.addWidget(refresh)
        controls.addStretch()
        card.layout.addLayout(controls)
        layout.addWidget(card, stretch=1)
        self.refresh()

    def refresh(self) -> None:
        self.events = self.context.events.list_published()
        self.table.setRowCount(len(self.events))
        for row, event in enumerate(self.events):
            sessions = self.context.events.list_sessions(event.event_id)
            for column, value in enumerate(
                (
                    event.event_id,
                    event.title,
                    event.organizer_id,
                    len(sessions),
                    format_datetime(event.start_time),
                )
            ):
                set_cell(self.table, row, column, value)
        if self.events:
            self.table.selectRow(0)
            self._show_detail(0, 0)
        else:
            self.detail.setText("当前没有已发布活动")

    def _show_detail(self, row: int, *_: object) -> None:
        if not 0 <= row < len(self.events):
            return
        event = self.events[row]
        sessions = self.context.events.list_sessions(event.event_id)
        self.detail.setText(
            f"{event.title}\n"
            + "；".join(
                f"{session.name}（{format_datetime(session.start_time)}）"
                for session in sessions
            )
        )

    def _take_down(self) -> None:
        event_id = selected_id(self.table)
        if event_id is None:
            return
        reason, accepted = QInputDialog.getMultiLineText(
            self,
            "强制下架",
            "请输入下架原因，操作将写入日志",
        )
        if not accepted:
            return
        try:
            self.context.events.cancel_event(
                self.context.user_id,
                event_id,
                reason,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, "活动已下架，全部场次与有效报名已处理")
        self.refresh()


class CategoryAdminPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.items: list[Category] = []
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(PageHeader("分类管理", "停用分类不影响已有活动"))
        card = Card()
        self.table = make_table(("ID", "名称", "状态"))
        self.table.verticalHeader().setDefaultSectionSize(44)
        card.layout.addWidget(self.table)
        controls = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("输入分类名称")
        controls.addWidget(self.name)
        for text, handler, variant in (
            ("新建", self._create, "primary"),
            ("重命名", self._rename, "normal"),
            ("启用或停用", self._toggle, "normal"),
            ("刷新", self.refresh, "normal"),
        ):
            button = QPushButton(text)
            if variant != "normal":
                button.setProperty("variant", variant)
            button.clicked.connect(handler)
            controls.addWidget(button)
        card.layout.addLayout(controls)
        layout.addWidget(card, stretch=1)
        self.refresh()

    def refresh(self) -> None:
        self.items = self.context.categories.list_all()
        self.table.setRowCount(len(self.items))
        for row, category in enumerate(self.items):
            set_cell(self.table, row, 0, category.category_id)
            set_cell(self.table, row, 1, category.name)
            self.table.setCellWidget(
                row,
                2,
                StatusBadge(
                    "启用" if category.enabled else "停用",
                    "success" if category.enabled else "neutral",
                ),
            )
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
        layout.setSpacing(14)
        layout.addWidget(PageHeader("用户与账号", "禁用组织者将同步取消其已发布活动"))
        card = Card()
        self.table = make_table(("ID", "学号", "用户名", "姓名", "角色", "状态"))
        self.table.verticalHeader().setDefaultSectionSize(44)
        card.layout.addWidget(self.table)
        controls = QHBoxLayout()
        disable = QPushButton("禁用选中账号")
        disable.setProperty("variant", "danger")
        disable.clicked.connect(self._disable)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(disable)
        controls.addWidget(refresh)
        controls.addStretch()
        card.layout.addLayout(controls)
        layout.addWidget(card, stretch=1)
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
            for column, value in enumerate(
                (user.user_id, user.student_id, user.username, user.name, roles)
            ):
                set_cell(self.table, row, column, value)
            self.table.setCellWidget(
                row,
                5,
                StatusBadge(
                    ACCOUNT_STATUS_TEXT[user.account_status],
                    "success"
                    if user.account_status is AccountStatus.ACTIVE
                    else "danger",
                ),
            )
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
        layout.setSpacing(14)
        layout.addWidget(PageHeader("平台统计与操作日志", "关键业务操作均可追溯"))
        self.metric_layout = QHBoxLayout()
        self.metric_layout.setSpacing(12)
        layout.addLayout(self.metric_layout)
        refresh = QPushButton("刷新统计与日志")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh, alignment=Qt.AlignmentFlag.AlignRight)
        log_card = Card()
        log_card.layout.addWidget(QLabel("最近操作日志"))
        self.log_table = make_table(
            ("ID", "操作者", "操作", "对象", "结果", "详情", "时间")
        )
        log_card.layout.addWidget(self.log_table)
        layout.addWidget(log_card, stretch=1)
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
        while self.metric_layout.count():
            item = self.metric_layout.takeAt(0)
            if item.widget() is not None:
                widget = item.widget()
                widget.hide()
                widget.deleteLater()
        for title, value in (
            ("平台用户", statistics.user_count),
            ("活动总数", statistics.event_count),
            ("已发布", statistics.published_event_count),
            ("报名记录", statistics.registration_count),
            ("完成签到", statistics.check_in_count),
        ):
            self.metric_layout.addWidget(MetricCard(title, str(value)))
        self.log_table.setRowCount(len(logs))
        for row, log in enumerate(logs):
            for column, value in enumerate(
                (
                    log.log_id,
                    log.actor_id or "系统",
                    log.action,
                    f"{log.entity_type}:{log.entity_id or ''}",
                    log.result.value,
                    log.details,
                    format_datetime(log.created_at),
                )
            ):
                set_cell(self.log_table, row, column, value)
