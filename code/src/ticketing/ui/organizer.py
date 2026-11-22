from datetime import UTC, datetime, timedelta

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError, ValidationError
from ticketing.models.entities import Event
from ticketing.services.events import EventInput, TicketTypeInput
from ticketing.ui.common import (
    EVENT_STATUS_TEXT,
    format_datetime,
    make_table,
    selected_id,
    set_cell,
    set_editor_datetime,
    show_error,
    show_info,
    utc_from_editor,
)


class OrganizerPage(QTabWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.events_page = OrganizerEventsPage(context)
        self.staff_page = StaffAndStatisticsPage(context)
        self.addTab(self.events_page, "我的活动")
        self.addTab(self.staff_page, "检票人员、统计与导出")
        self.currentChanged.connect(self.refresh)

    def refresh(self, *_: object) -> None:
        self.currentWidget().refresh()


class EventEditorDialog(QDialog):
    def __init__(
        self,
        context: ApplicationContext,
        event_id: int | None = None,
    ) -> None:
        super().__init__()
        self.context = context
        self.event_id = event_id
        self.setWindowTitle("编辑活动" if event_id else "创建活动")
        self.resize(700, 700)
        outer = QVBoxLayout(self)
        form = QFormLayout()
        self.category = QComboBox()
        for category in context.categories.list_all(enabled_only=True):
            self.category.addItem(category.name, category.category_id)
        self.title = QLineEdit()
        self.location = QLineEdit()
        self.contact = QLineEdit()
        self.start_time = self._datetime_editor()
        self.end_time = self._datetime_editor()
        self.deadline = self._datetime_editor()
        self.description = QPlainTextEdit()
        form.addRow("分类", self.category)
        form.addRow("标题", self.title)
        form.addRow("地点", self.location)
        form.addRow("联系方式", self.contact)
        form.addRow("开始时间", self.start_time)
        form.addRow("结束时间", self.end_time)
        form.addRow("报名截止", self.deadline)
        form.addRow("简介", self.description)
        outer.addLayout(form)

        outer.addWidget(QLabel("票种（名称与容量）"))
        self.ticket_table = make_table(("名称", "容量"))
        self.ticket_table.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        outer.addWidget(self.ticket_table)
        ticket_buttons = QHBoxLayout()
        add_ticket = QPushButton("添加票种")
        add_ticket.clicked.connect(self._add_ticket)
        remove_ticket = QPushButton("移除票种")
        remove_ticket.clicked.connect(self._remove_ticket)
        ticket_buttons.addWidget(add_ticket)
        ticket_buttons.addWidget(remove_ticket)
        outer.addLayout(ticket_buttons)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        if event_id is None:
            self._set_defaults()
        else:
            self._load_event()

    @staticmethod
    def _datetime_editor() -> QDateTimeEdit:
        editor = QDateTimeEdit()
        editor.setDisplayFormat("yyyy-MM-dd HH:mm")
        editor.setCalendarPopup(True)
        return editor

    def _set_defaults(self) -> None:
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        set_editor_datetime(self.start_time, now + timedelta(days=2))
        set_editor_datetime(self.end_time, now + timedelta(days=2, hours=2))
        set_editor_datetime(self.deadline, now + timedelta(days=1))
        self._add_ticket()

    def _load_event(self) -> None:
        event = self.context.events.get_event(self.event_id)
        index = self.category.findData(event.category_id)
        if index >= 0:
            self.category.setCurrentIndex(index)
        self.title.setText(event.title)
        self.location.setText(event.location)
        self.contact.setText(event.contact)
        set_editor_datetime(self.start_time, event.start_time)
        set_editor_datetime(self.end_time, event.end_time)
        set_editor_datetime(self.deadline, event.registration_deadline)
        self.description.setPlainText(event.description)
        self.ticket_table.setRowCount(0)
        for ticket in self.context.events.list_ticket_types(event.event_id):
            self._add_ticket(ticket.name, ticket.capacity)

    def _add_ticket(self, name: str = "普通票", capacity: int = 100) -> None:
        row = self.ticket_table.rowCount()
        self.ticket_table.insertRow(row)
        self.ticket_table.setItem(row, 0, QTableWidgetItem(name))
        capacity_editor = QSpinBox()
        capacity_editor.setRange(1, 1000000)
        capacity_editor.setValue(capacity)
        self.ticket_table.setCellWidget(row, 1, capacity_editor)

    def _remove_ticket(self) -> None:
        row = self.ticket_table.currentRow()
        if row >= 0:
            self.ticket_table.removeRow(row)

    def _save(self) -> None:
        try:
            tickets = []
            for row in range(self.ticket_table.rowCount()):
                name_item = self.ticket_table.item(row, 0)
                capacity_editor = self.ticket_table.cellWidget(row, 1)
                if name_item is None or not isinstance(capacity_editor, QSpinBox):
                    raise ValidationError("票种信息不完整")
                tickets.append(
                    TicketTypeInput(name_item.text(), capacity_editor.value())
                )
            if self.category.currentData() is None:
                raise ValidationError("请选择活动分类")
            data = EventInput(
                category_id=self.category.currentData(),
                title=self.title.text(),
                start_time=utc_from_editor(self.start_time),
                end_time=utc_from_editor(self.end_time),
                location=self.location.text(),
                registration_deadline=utc_from_editor(self.deadline),
                description=self.description.toPlainText(),
                contact=self.contact.text(),
                ticket_types=tuple(tickets),
            )
            if self.event_id is None:
                event = self.context.events.create_event(self.context.user_id, data)
            else:
                event = self.context.events.update_event(
                    self.context.user_id,
                    self.event_id,
                    data,
                )
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, f"活动《{event.title}》已保存")
        self.accept()


class OrganizerEventsPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.events: list[Event] = []
        layout = QVBoxLayout(self)
        self.table = make_table(("ID", "标题", "开始时间", "状态", "审核或取消意见"))
        self.table.currentCellChanged.connect(self._show_comment)
        layout.addWidget(self.table)
        self.comment = QLabel("选择活动后显示审核或取消意见")
        self.comment.setWordWrap(True)
        layout.addWidget(self.comment)
        buttons = QHBoxLayout()
        for text, handler in (
            ("新建活动", self._create),
            ("编辑", self._edit),
            ("提交审核", self._submit),
            ("取消活动", self._cancel),
            ("刷新", self.refresh),
        ):
            button = QPushButton(text)
            button.clicked.connect(handler)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.events = self.context.events.list_own(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(self.events))
        for row, event in enumerate(self.events):
            values = (
                event.event_id,
                event.title,
                format_datetime(event.start_time),
                EVENT_STATUS_TEXT[event.status],
                event.review_comment or "",
            )
            for column, value in enumerate(values):
                set_cell(self.table, row, column, value)
        if self.events:
            self.table.selectRow(0)

    def _selected_event(self) -> Event | None:
        row = self.table.currentRow()
        return self.events[row] if 0 <= row < len(self.events) else None

    def _create(self) -> None:
        if EventEditorDialog(self.context).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def _edit(self) -> None:
        event = self._selected_event()
        if event is None:
            return
        dialog = EventEditorDialog(self.context, event.event_id)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def _submit(self) -> None:
        event = self._selected_event()
        if event is None:
            return
        try:
            self.context.events.submit_for_review(
                self.context.user_id,
                event.event_id,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, "活动已提交审核")
        self.refresh()

    def _cancel(self) -> None:
        event = self._selected_event()
        if event is None:
            return
        reason, accepted = QInputDialog.getMultiLineText(
            self,
            "取消活动",
            "请输入取消原因",
        )
        if not accepted:
            return
        try:
            self.context.events.cancel_event(
                self.context.user_id,
                event.event_id,
                reason,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, "活动已取消")
        self.refresh()

    def _show_comment(self, row: int, *_: object) -> None:
        if 0 <= row < len(self.events):
            self.comment.setText(self.events[row].review_comment or "暂无意见")


class StaffAndStatisticsPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.events: list[Event] = []
        layout = QVBoxLayout(self)
        selector = QHBoxLayout()
        selector.addWidget(QLabel("选择活动"))
        self.event_selector = QComboBox()
        self.event_selector.currentIndexChanged.connect(self._load_selected)
        selector.addWidget(self.event_selector, stretch=1)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        selector.addWidget(refresh)
        layout.addLayout(selector)

        layout.addWidget(QLabel("检票人员"))
        self.staff_table = make_table(("ID", "学号", "用户名", "姓名"))
        layout.addWidget(self.staff_table)
        staff_controls = QHBoxLayout()
        self.student_id = QLineEdit()
        self.student_id.setPlaceholderText("输入用户学号")
        assign = QPushButton("分配")
        assign.clicked.connect(self._assign)
        remove = QPushButton("移除选中人员")
        remove.clicked.connect(self._remove)
        staff_controls.addWidget(self.student_id)
        staff_controls.addWidget(assign)
        staff_controls.addWidget(remove)
        layout.addLayout(staff_controls)

        layout.addWidget(QLabel("报名统计"))
        self.statistics_table = make_table(
            ("票种", "容量", "成功", "候补", "签到", "缺席", "取消")
        )
        layout.addWidget(self.statistics_table)
        export = QPushButton("导出报名名单 CSV")
        export.clicked.connect(self._export)
        layout.addWidget(export)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.events = self.context.events.list_own(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        self.event_selector.blockSignals(True)
        self.event_selector.clear()
        for event in self.events:
            self.event_selector.addItem(event.title, event.event_id)
        self.event_selector.blockSignals(False)
        self._load_selected()

    def _selected_event_id(self) -> int | None:
        return self.event_selector.currentData()

    def _load_selected(self, *_: object) -> None:
        event_id = self._selected_event_id()
        if event_id is None:
            self.staff_table.setRowCount(0)
            self.statistics_table.setRowCount(0)
            return
        try:
            staff = self.context.events.list_staff(self.context.user_id, event_id)
            statistics = self.context.statistics.event_statistics(
                self.context.user_id,
                event_id,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.staff_table.setRowCount(len(staff))
        for row, user in enumerate(staff):
            for column, value in enumerate(
                (user.user_id, user.student_id, user.username, user.name)
            ):
                set_cell(self.staff_table, row, column, value)
        self.statistics_table.setRowCount(len(statistics.tickets))
        for row, ticket in enumerate(statistics.tickets):
            values = (
                ticket.name,
                ticket.capacity,
                ticket.confirmed,
                ticket.waitlisted,
                ticket.checked_in,
                ticket.absent,
                ticket.cancelled,
            )
            for column, value in enumerate(values):
                set_cell(self.statistics_table, row, column, value)

    def _assign(self) -> None:
        event_id = self._selected_event_id()
        if event_id is None:
            return
        try:
            self.context.events.assign_staff_by_student_id(
                self.context.user_id,
                event_id,
                self.student_id.text(),
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.student_id.clear()
        show_info(self, "检票人员已分配")
        self._load_selected()

    def _remove(self) -> None:
        event_id = self._selected_event_id()
        user_id = selected_id(self.staff_table)
        if event_id is None or user_id is None:
            return
        try:
            self.context.events.remove_staff(
                self.context.user_id,
                event_id,
                user_id,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self._load_selected()

    def _export(self) -> None:
        event_id = self._selected_event_id()
        if event_id is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出报名名单",
            f"event-{event_id}-registrations.csv",
            "CSV 文件 (*.csv)",
        )
        if not path:
            return
        try:
            output = self.context.statistics.export_event_registrations(
                self.context.user_id,
                event_id,
                path,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        show_info(self, f"名单已导出到 {output}")
