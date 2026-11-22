from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.models.entities import Event, Registration, TicketType
from ticketing.models.enums import RegistrationStatus, Role
from ticketing.ui.common import (
    APPLICATION_STATUS_TEXT,
    EVENT_STATUS_TEXT,
    REGISTRATION_STATUS_TEXT,
    format_datetime,
    make_table,
    set_cell,
    show_error,
    show_info,
)


class ParticipantPage(QTabWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.browse_page = BrowseEventsPage(context)
        self.registrations_page = MyRegistrationsPage(context)
        self.application_page = OrganizerApplicationPage(context)
        self.addTab(self.browse_page, "浏览与报名")
        self.addTab(self.registrations_page, "我的报名")
        self.addTab(self.application_page, "组织者资质申请")
        self.currentChanged.connect(self.refresh)

    def refresh(self, *_: object) -> None:
        self.currentWidget().refresh()


class BrowseEventsPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.events: list[Event] = []
        self.tickets: list[TicketType] = []
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        header.addWidget(QLabel("已发布活动"))
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)
        layout.addLayout(header)

        self.event_table = make_table(
            ("ID", "标题", "地点", "开始时间", "报名截止", "状态")
        )
        self.event_table.currentCellChanged.connect(self._show_event)
        layout.addWidget(self.event_table, stretch=2)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(130)
        layout.addWidget(self.details)
        self.ticket_table = make_table(("ID", "票种", "容量", "已报名", "剩余名额"))
        layout.addWidget(self.ticket_table)
        self.register_button = QPushButton("报名选中的票种")
        self.register_button.clicked.connect(self._register)
        layout.addWidget(self.register_button)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.events = self.context.events.list_published()
        except TicketingError as error:
            show_error(self, error)
            return
        self.event_table.setRowCount(len(self.events))
        for row, event in enumerate(self.events):
            values = (
                event.event_id,
                event.title,
                event.location,
                format_datetime(event.start_time),
                format_datetime(event.registration_deadline),
                EVENT_STATUS_TEXT[event.status],
            )
            for column, value in enumerate(values):
                set_cell(self.event_table, row, column, value)
        if self.events:
            self.event_table.selectRow(0)
            self._show_event(0, 0)
        else:
            self.details.clear()
            self.ticket_table.setRowCount(0)

    def _show_event(self, row: int, *_: object) -> None:
        if not 0 <= row < len(self.events):
            return
        event = self.events[row]
        self.details.setPlainText(
            f"简介：{event.description}\n"
            f"联系方式：{event.contact}\n"
            f"结束时间：{format_datetime(event.end_time)}"
        )
        try:
            self.tickets = self.context.events.list_ticket_types(event.event_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.ticket_table.setRowCount(len(self.tickets))
        for row, ticket in enumerate(self.tickets):
            values = (
                ticket.ticket_type_id,
                ticket.name,
                ticket.capacity,
                ticket.registered_count,
                ticket.capacity - ticket.registered_count,
            )
            for column, value in enumerate(values):
                set_cell(self.ticket_table, row, column, value)
        if self.tickets:
            self.ticket_table.selectRow(0)

    def _register(self) -> None:
        row = self.ticket_table.currentRow()
        if not 0 <= row < len(self.tickets):
            QMessageBox.warning(self, "未选择", "请先选择活动和票种")
            return
        try:
            registration = self.context.registrations.register(
                self.context.user_id,
                self.tickets[row].ticket_type_id,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        message = (
            f"已加入候补，队列位置：{registration.queue_position}"
            if registration.status is RegistrationStatus.WAITLISTED
            else "报名成功，签到凭证已生成"
        )
        show_info(self, message)
        self.refresh()


class MyRegistrationsPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.items: list[Registration] = []
        self.code_registration_id: int | None = None
        layout = QVBoxLayout(self)
        self.table = make_table(("ID", "活动", "票种", "状态", "候补位置", "报名时间"))
        self.table.currentCellChanged.connect(self._selection_changed)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        self.code_button = QPushButton("出示动态签到码")
        self.code_button.clicked.connect(self._start_code)
        cancel = QPushButton("取消选中报名或候补")
        cancel.clicked.connect(self._cancel)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        buttons.addWidget(self.code_button)
        buttons.addWidget(cancel)
        buttons.addWidget(refresh)
        layout.addLayout(buttons)
        self.code = QLineEdit()
        self.code.setReadOnly(True)
        self.code.setPlaceholderText("选择报名成功的记录后出示动态码")
        layout.addWidget(self.code)
        code_footer = QHBoxLayout()
        self.expiry = QLabel()
        copy = QPushButton("复制签到码")
        copy.clicked.connect(self._copy_code)
        code_footer.addWidget(self.expiry)
        code_footer.addWidget(copy)
        layout.addLayout(code_footer)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._refresh_code)
        self.timer.start()
        self.refresh()

    def refresh(self) -> None:
        self.code_registration_id = None
        self.code.clear()
        self.expiry.clear()
        try:
            self.items = self.context.registrations.list_for_user(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(self.items))
        for row, registration in enumerate(self.items):
            event = self.context.events.get_event(registration.event_id)
            ticket = next(
                ticket
                for ticket in self.context.events.list_ticket_types(event.event_id)
                if ticket.ticket_type_id == registration.ticket_type_id
            )
            values = (
                registration.registration_id,
                event.title,
                ticket.name,
                REGISTRATION_STATUS_TEXT[registration.status],
                registration.queue_position or "",
                format_datetime(registration.registered_at),
            )
            for column, value in enumerate(values):
                set_cell(self.table, row, column, value)
        if self.items:
            self.table.selectRow(0)

    def _selected_registration(self) -> Registration | None:
        row = self.table.currentRow()
        return self.items[row] if 0 <= row < len(self.items) else None

    def _cancel(self) -> None:
        registration = self._selected_registration()
        if registration is None:
            QMessageBox.warning(self, "未选择", "请先选择报名记录")
            return
        answer = QMessageBox.question(
            self,
            "确认取消",
            "确定取消选中的报名或候补吗？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.context.registrations.cancel(
                self.context.user_id,
                registration.registration_id,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, "报名或候补已取消；如有候补，系统已自动递补")
        self.refresh()

    def _start_code(self) -> None:
        registration = self._selected_registration()
        if registration is None:
            QMessageBox.warning(self, "未选择", "请先选择报名记录")
            return
        self.code_registration_id = registration.registration_id
        self._refresh_code()

    def _selection_changed(self, *_: object) -> None:
        self.code_registration_id = None
        self.code.clear()
        self.expiry.clear()

    def _refresh_code(self) -> None:
        if self.code_registration_id is None:
            return
        try:
            dynamic = self.context.check_in.generate_dynamic_code(
                self.context.user_id,
                self.code_registration_id,
            )
        except TicketingError as error:
            self.code_registration_id = None
            self.code.clear()
            self.expiry.setText(str(error))
            return
        self.code.setText(dynamic.code)
        self.expiry.setText(f"有效至 {format_datetime(dynamic.expires_at)}")

    def _copy_code(self) -> None:
        if self.code.text():
            QApplication.clipboard().setText(self.code.text())
            self.expiry.setText("签到码已复制")


class OrganizerApplicationPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        layout = QVBoxLayout(self)
        if Role.ORGANIZER in context.current_user.roles:
            layout.addWidget(QLabel("你已具备组织者角色，可以使用组织者功能。"))
        layout.addWidget(QLabel("申请材料"))
        self.material = QPlainTextEdit()
        self.material.setPlaceholderText("说明组织经验、所属社团或其他资质")
        layout.addWidget(self.material)
        submit = QPushButton("提交申请")
        submit.clicked.connect(self._submit)
        layout.addWidget(submit)
        layout.addWidget(QLabel("申请记录"))
        self.table = make_table(("ID", "材料", "状态", "审核意见", "提交时间"))
        layout.addWidget(self.table)
        self.refresh()

    def refresh(self) -> None:
        try:
            applications = self.context.applications.list_for_user(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(applications))
        for row, application in enumerate(applications):
            values = (
                application.application_id,
                application.material,
                APPLICATION_STATUS_TEXT[application.status],
                application.review_comment or "",
                format_datetime(application.submitted_at),
            )
            for column, value in enumerate(values):
                set_cell(self.table, row, column, value)

    def _submit(self) -> None:
        try:
            self.context.applications.submit(
                self.context.user_id,
                self.material.toPlainText(),
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.material.clear()
        show_info(self, "组织者资质申请已提交")
        self.refresh()
