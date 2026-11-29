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
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError, ValidationError
from ticketing.models.entities import Event
from ticketing.models.enums import EventStatus
from ticketing.services.events import EventInput, SessionInput, TicketTypeInput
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


class SessionEditor(Card):
    def __init__(self) -> None:
        super().__init__()
        header = QHBoxLayout()
        header.addWidget(QLabel("场次设置"))
        header.addStretch()
        self.layout.addLayout(header)
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        self.name = QLineEdit("默认场次")
        self.location = QLineEdit()
        self.start_time = self._datetime_editor(now + timedelta(days=2))
        self.end_time = self._datetime_editor(now + timedelta(days=2, hours=2))
        self.deadline = self._datetime_editor(now + timedelta(days=1))
        form = QFormLayout()
        form.setSpacing(10)
        form.addRow("场次名称 *", self.name)
        form.addRow("开始时间 *", self.start_time)
        form.addRow("结束时间 *", self.end_time)
        form.addRow("活动地点 *", self.location)
        form.addRow("报名截止 *", self.deadline)
        self.layout.addLayout(form)
        self.layout.addWidget(QLabel("该场次的票种与容量"))
        self.ticket_table = make_table(("票种名称", "容量"))
        self.ticket_table.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        self.ticket_table.setMaximumHeight(150)
        self.layout.addWidget(self.ticket_table)
        buttons = QHBoxLayout()
        add = QPushButton("添加票种")
        add.clicked.connect(self._add_ticket)
        remove = QPushButton("移除票种")
        remove.clicked.connect(self.remove_selected_ticket)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch()
        self.layout.addLayout(buttons)
        self.add_ticket()

    @staticmethod
    def _datetime_editor(value: datetime) -> QDateTimeEdit:
        editor = QDateTimeEdit()
        editor.setDisplayFormat("yyyy-MM-dd HH:mm")
        editor.setCalendarPopup(True)
        set_editor_datetime(editor, value)
        return editor

    def _add_ticket(self) -> None:
        self.add_ticket()

    def add_ticket(self, name: str = "普通票", capacity: int = 100) -> None:
        row = self.ticket_table.rowCount()
        self.ticket_table.insertRow(row)
        self.ticket_table.setItem(row, 0, QTableWidgetItem(name))
        editor = QSpinBox()
        editor.setRange(1, 1000000)
        editor.setValue(capacity)
        self.ticket_table.setCellWidget(row, 1, editor)

    def remove_selected_ticket(self) -> None:
        row = self.ticket_table.currentRow()
        if row >= 0:
            self.ticket_table.removeRow(row)

    def load(self, session: SessionInput, tickets: list[TicketTypeInput]) -> None:
        self.name.setText(session.name)
        self.location.setText(session.location)
        set_editor_datetime(self.start_time, session.start_time)
        set_editor_datetime(self.end_time, session.end_time)
        set_editor_datetime(self.deadline, session.registration_deadline)
        self.ticket_table.setRowCount(0)
        for ticket in tickets:
            self.add_ticket(ticket.name, ticket.capacity)

    def to_input(self) -> SessionInput:
        tickets = []
        for row in range(self.ticket_table.rowCount()):
            name_item = self.ticket_table.item(row, 0)
            capacity_editor = self.ticket_table.cellWidget(row, 1)
            if name_item is None or not isinstance(capacity_editor, QSpinBox):
                raise ValidationError("票种信息不完整")
            tickets.append(TicketTypeInput(name_item.text(), capacity_editor.value()))
        return SessionInput(
            name=self.name.text(),
            start_time=utc_from_editor(self.start_time),
            end_time=utc_from_editor(self.end_time),
            location=self.location.text(),
            registration_deadline=utc_from_editor(self.deadline),
            ticket_types=tuple(tickets),
        )


class EventEditorDialog(QDialog):
    def __init__(
        self,
        context: ApplicationContext,
        event_id: int | None = None,
    ) -> None:
        super().__init__()
        self.context = context
        self.event_id = event_id
        self.session_editors: list[SessionEditor] = []
        self.setWindowTitle("编辑活动" if event_id else "创建活动")
        self.resize(800, 820)
        outer = QVBoxLayout(self)
        outer.setSpacing(14)
        outer.addWidget(
            PageHeader(
                "编辑活动" if event_id else "创建活动",
                "活动可包含多个场次，每个场次独立设置时间、地点和票种",
            )
        )
        self.category = QComboBox()
        for category in context.categories.list_all(enabled_only=True):
            self.category.addItem(category.name, category.category_id)
        self.title = QLineEdit()
        self.contact = QLineEdit()
        self.description = QPlainTextEdit()
        self.description.setMaximumHeight(100)

        basic_card = Card()
        basic_card.layout.addWidget(QLabel("活动基本信息"))
        form = QFormLayout()
        form.addRow("活动名称 *", self.title)
        form.addRow("分类 *", self.category)
        form.addRow("联系方式 *", self.contact)
        form.addRow("活动简介 *", self.description)
        basic_card.layout.addLayout(form)
        outer.addWidget(basic_card)

        sessions_card = Card()
        header = QHBoxLayout()
        header.addWidget(QLabel("场次列表"))
        header.addStretch()
        remove_session = QPushButton("移除最后场次")
        remove_session.setProperty("variant", "danger")
        remove_session.clicked.connect(self._remove_last_session)
        header.addWidget(remove_session)
        add_session = QPushButton("添加场次")
        add_session.setProperty("variant", "primary")
        add_session.clicked.connect(self._add_session)
        header.addWidget(add_session)
        sessions_card.layout.addLayout(header)
        self.sessions_scroll = QScrollArea()
        self.sessions_scroll.setWidgetResizable(True)
        self.sessions_container = QWidget()
        self.sessions_layout = QVBoxLayout(self.sessions_container)
        self.sessions_layout.setSpacing(12)
        self.sessions_scroll.setWidget(self.sessions_container)
        sessions_card.layout.addWidget(self.sessions_scroll)
        outer.addWidget(sessions_card, stretch=1)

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

    def _set_defaults(self) -> None:
        self._add_session()

    def _add_session(self) -> None:
        editor = SessionEditor()
        self.session_editors.append(editor)
        self.sessions_layout.addWidget(editor)

    def _remove_last_session(self) -> None:
        if len(self.session_editors) == 1:
            show_error(self, ValidationError("活动至少保留一个场次"))
            return
        editor = self.session_editors.pop()
        self.sessions_layout.removeWidget(editor)
        editor.hide()
        editor.deleteLater()

    @property
    def location(self) -> QLineEdit:
        return self.session_editors[0].location

    @property
    def start_time(self) -> QDateTimeEdit:
        return self.session_editors[0].start_time

    @property
    def end_time(self) -> QDateTimeEdit:
        return self.session_editors[0].end_time

    @property
    def deadline(self) -> QDateTimeEdit:
        return self.session_editors[0].deadline

    @property
    def ticket_table(self) -> QTableWidget:
        return self.session_editors[0].ticket_table

    def _load_event(self) -> None:
        event = self.context.events.get_event(self.event_id)
        index = self.category.findData(event.category_id)
        if index >= 0:
            self.category.setCurrentIndex(index)
        self.title.setText(event.title)
        self.contact.setText(event.contact)
        self.description.setPlainText(event.description)
        for session in self.context.events.list_sessions(event.event_id):
            editor = SessionEditor()
            tickets = [
                TicketTypeInput(ticket.name, ticket.capacity)
                for ticket in self.context.events.list_ticket_types_for_session(
                    session.session_id
                )
            ]
            editor.load(
                SessionInput(
                    name=session.name,
                    start_time=session.start_time,
                    end_time=session.end_time,
                    location=session.location,
                    registration_deadline=session.registration_deadline,
                ),
                tickets,
            )
            self.session_editors.append(editor)
            self.sessions_layout.addWidget(editor)

    def _add_ticket(self, name: str = "普通票", capacity: int = 100) -> None:
        if self.session_editors:
            self.session_editors[0].add_ticket(name, capacity)

    def remove_selected_ticket(self) -> None:
        if self.session_editors:
            self.session_editors[0].remove_selected_ticket()

    def _save(self) -> None:
        try:
            sessions = tuple(editor.to_input() for editor in self.session_editors)
            if not sessions:
                raise ValidationError("活动至少需要一个场次")
            if self.category.currentData() is None:
                raise ValidationError("请选择活动分类")
            first = sessions[0]
            data = EventInput(
                category_id=self.category.currentData(),
                title=self.title.text(),
                start_time=first.start_time,
                end_time=max(session.end_time for session in sessions),
                location=first.location,
                registration_deadline=first.registration_deadline,
                description=self.description.toPlainText(),
                contact=self.contact.text(),
                ticket_types=(),
                sessions=sessions,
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
        show_info(self, f"活动《{event.title}》及其 {len(sessions)} 个场次已保存")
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
        self.table.verticalHeader().setDefaultSectionSize(44)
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

        for session in statistics.sessions:
            session_label = QLabel(session.name)
            session_label.setObjectName("sectionTitle")
            self.progress_layout.addWidget(session_label)
            for ticket in session.tickets:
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
