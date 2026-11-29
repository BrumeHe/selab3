from datetime import UTC, datetime, timedelta

from PySide6.QtCore import Qt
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
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError, ValidationError
from ticketing.models.entities import Event
from ticketing.models.enums import EventStatus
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
from ticketing.ui.widgets import Card, MetricCard, PageHeader, StatusBadge


class OrganizerPage(QTabWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.events_page = OrganizerEventsPage(context)
        self.staff_page = StaffAndStatisticsPage(context)
        self.addTab(self.events_page, "我的活动")
        self.addTab(self.staff_page, "数据统计与检票管理")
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
        self.resize(760, 780)
        outer = QVBoxLayout(self)
        outer.setSpacing(14)
        outer.addWidget(
            PageHeader(
                "编辑活动" if event_id else "创建活动",
                "按分组填写信息，保存后活动进入草稿状态",
            )
        )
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

        basic_card = Card()
        basic_card.layout.addWidget(QLabel("基本信息"))
        basic_form = QFormLayout()
        basic_form.setSpacing(12)
        basic_form.addRow("活动名称 *", self.title)
        basic_form.addRow("分类 *", self.category)
        basic_form.addRow("联系方式 *", self.contact)
        basic_form.addRow("活动简介 *", self.description)
        basic_card.layout.addLayout(basic_form)
        outer.addWidget(basic_card)

        time_card = Card()
        time_card.layout.addWidget(QLabel("时间地点"))
        time_form = QFormLayout()
        time_form.setSpacing(12)
        time_form.addRow("开始时间 *", self.start_time)
        time_form.addRow("结束时间 *", self.end_time)
        time_form.addRow("活动地点 *", self.location)
        time_form.addRow("报名截止 *", self.deadline)
        time_card.layout.addLayout(time_form)
        outer.addWidget(time_card)

        ticket_card = Card()
        ticket_card.layout.addWidget(QLabel("票种与容量"))
        self.ticket_table = make_table(("票种名称", "容量"))
        self.ticket_table.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        self.ticket_table.setMaximumHeight(180)
        ticket_card.layout.addWidget(self.ticket_table)
        ticket_buttons = QHBoxLayout()
        add_ticket = QPushButton("添加票种")
        add_ticket.clicked.connect(self._add_ticket)
        remove_ticket = QPushButton("移除票种")
        remove_ticket.setProperty("variant", "danger")
        remove_ticket.clicked.connect(self._remove_ticket)
        ticket_buttons.addWidget(add_ticket)
        ticket_buttons.addWidget(remove_ticket)
        ticket_buttons.addStretch()
        ticket_card.layout.addLayout(ticket_buttons)
        outer.addWidget(ticket_card)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setProperty(
            "variant", "primary"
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
        layout.setSpacing(14)
        layout.addWidget(PageHeader("我的活动", "管理草稿、审核进度和已发布活动"))
        card = Card()
        self.table = make_table(("ID", "标题", "开始时间", "状态", "审核或取消意见"))
        self.table.currentCellChanged.connect(self._show_comment)
        card.layout.addWidget(self.table)
        self.comment = QLabel("选择活动后显示审核或取消意见")
        self.comment.setObjectName("muted")
        self.comment.setWordWrap(True)
        card.layout.addWidget(self.comment)
        layout.addWidget(card, stretch=1)

        buttons = QHBoxLayout()
        for text, handler, variant in (
            ("新建活动", self._create, "primary"),
            ("编辑", self._edit, "normal"),
            ("提交审核", self._submit, "primary"),
            ("取消活动", self._cancel, "danger"),
            ("刷新", self.refresh, "normal"),
        ):
            button = QPushButton(text)
            if variant != "normal":
                button.setProperty("variant", variant)
            button.clicked.connect(handler)
            buttons.addWidget(button)
        buttons.addStretch()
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
            for column, value in enumerate(
                (event.event_id, event.title, format_datetime(event.start_time))
            ):
                set_cell(self.table, row, column, value)
            tone = {
                EventStatus.PUBLISHED: "success",
                EventStatus.PENDING_REVIEW: "warning",
                EventStatus.REJECTED: "danger",
                EventStatus.CANCELLED: "neutral",
            }.get(event.status, "neutral")
            self.table.setCellWidget(
                row,
                3,
                StatusBadge(EVENT_STATUS_TEXT[event.status], tone),
            )
            set_cell(self.table, row, 4, event.review_comment or "")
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
        outer = QVBoxLayout(self)
        outer.setSpacing(14)
        outer.addWidget(
            PageHeader("数据统计与检票管理", "所有指标均来自当前活动的真实报名数据")
        )
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(14)
        selector = QHBoxLayout()
        selector.addWidget(QLabel("当前活动"))
        self.event_selector = QComboBox()
        self.event_selector.currentIndexChanged.connect(self._load_selected)
        selector.addWidget(self.event_selector, stretch=1)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        selector.addWidget(refresh)
        layout.addLayout(selector)

        self.metric_layout = QHBoxLayout()
        self.metric_layout.setSpacing(12)
        layout.addLayout(self.metric_layout)
        progress_card = Card()
        progress_card.layout.addWidget(QLabel("票种容量与签到结构"))
        self.progress_layout = QVBoxLayout()
        progress_card.layout.addLayout(self.progress_layout)
        layout.addWidget(progress_card)

        staff_card = Card()
        staff_card.layout.addWidget(QLabel("检票人员"))
        self.staff_table = make_table(("ID", "学号", "用户名", "姓名"))
        self.staff_table.setMaximumHeight(220)
        staff_card.layout.addWidget(self.staff_table)
        staff_controls = QHBoxLayout()
        self.student_id = QLineEdit()
        self.student_id.setPlaceholderText("输入用户学号添加检票人员")
        assign = QPushButton("分配")
        assign.setProperty("variant", "primary")
        assign.clicked.connect(self._assign)
        remove = QPushButton("移除选中人员")
        remove.setProperty("variant", "danger")
        remove.clicked.connect(self._remove)
        staff_controls.addWidget(self.student_id)
        staff_controls.addWidget(assign)
        staff_controls.addWidget(remove)
        staff_card.layout.addLayout(staff_controls)
        layout.addWidget(staff_card)
        export = QPushButton("导出报名名单 CSV")
        export.setProperty("variant", "primary")
        export.clicked.connect(self._export)
        layout.addWidget(export, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addStretch()
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll, stretch=1)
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
        self._clear(self.metric_layout)
        self._clear(self.progress_layout)
        event_id = self._selected_event_id()
        if event_id is None:
            self.staff_table.setRowCount(0)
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
        capacity = sum(ticket.capacity for ticket in statistics.tickets)
        occupied = sum(
            ticket.confirmed + ticket.checked_in + ticket.absent
            for ticket in statistics.tickets
        )
        checked_in = sum(ticket.checked_in for ticket in statistics.tickets)
        waitlisted = sum(ticket.waitlisted for ticket in statistics.tickets)
        for title, value, detail in (
            ("总容量", str(capacity), "全部票种"),
            (
                "有效报名",
                str(occupied),
                f"容量占用 {occupied / capacity:.1%}" if capacity else "暂无票种",
            ),
            (
                "已签到",
                str(checked_in),
                f"签到率 {checked_in / occupied:.1%}" if occupied else "暂无报名",
            ),
            ("候补中", str(waitlisted), "按队列自动递补"),
        ):
            self.metric_layout.addWidget(MetricCard(title, value, detail))

        for ticket in statistics.tickets:
            ticket_occupied = ticket.confirmed + ticket.checked_in + ticket.absent
            row = QHBoxLayout()
            label = QLabel(
                f"{ticket.name}  {ticket_occupied}/{ticket.capacity} · "
                f"签到 {ticket.checked_in} · 候补 {ticket.waitlisted}"
            )
            progress = QProgressBar()
            progress.setRange(0, ticket.capacity)
            progress.setValue(ticket_occupied)
            progress.setFormat("%v / %m")
            row.addWidget(label, stretch=1)
            row.addWidget(progress, stretch=1)
            self.progress_layout.addLayout(row)

        self.staff_table.setRowCount(len(staff))
        for row, user in enumerate(staff):
            for column, value in enumerate(
                (user.user_id, user.student_id, user.username, user.name)
            ):
                set_cell(self.staff_table, row, column, value)

    @staticmethod
    def _clear(layout: QVBoxLayout | QHBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                widget = item.widget()
                widget.hide()
                widget.deleteLater()
            elif item.layout() is not None:
                StaffAndStatisticsPage._clear(item.layout())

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
