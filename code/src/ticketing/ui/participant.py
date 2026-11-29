from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.models.entities import Event, EventSession, Registration, TicketType
from ticketing.models.enums import RegistrationStatus, Role, SessionStatus
from ticketing.ui.common import (
    APPLICATION_STATUS_TEXT,
    REGISTRATION_STATUS_TEXT,
    format_datetime,
    make_table,
    set_cell,
    show_error,
    show_info,
)
from ticketing.ui.ticket_dialog import DynamicTicketDialog
from ticketing.ui.widgets import (
    Card,
    PageHeader,
    StatusBadge,
    TicketCard,
    make_text_label,
)


class ParticipantPage(QTabWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.browse_page = BrowseEventsPage(context)
        self.registrations_page = MyRegistrationsPage(context)
        self.application_page = OrganizerApplicationPage(context)
        self.addTab(self.browse_page, "校园活动")
        self.addTab(self.registrations_page, "我的报名")
        self.addTab(self.application_page, "组织者资质")
        self.currentChanged.connect(self.refresh)

    def refresh(self, *_: object) -> None:
        self.currentWidget().refresh()


class EventCard(TicketCard):
    def __init__(
        self,
        event: Event,
        category_name: str,
        sessions: list[EventSession],
        tickets_by_session: dict[int, list[TicketType]],
    ) -> None:
        super().__init__()
        self.activity = event
        self.sessions = sessions
        self.tickets_by_session = tickets_by_session
        self.setMinimumHeight(290)
        header = QHBoxLayout()
        header.addWidget(StatusBadge(category_name, "neutral"))
        header.addStretch()
        header.addWidget(StatusBadge(f"{len(sessions)} 个可报名场次", "success"))
        self.body.addLayout(header)
        title = QLabel(event.title)
        title.setObjectName("cardTitle")
        title.setWordWrap(True)
        self.body.addWidget(title)

        self.session_selector = QComboBox()
        for session in sessions:
            self.session_selector.addItem(session.name, session.session_id)
        self.session_selector.currentIndexChanged.connect(self._load_tickets)
        self.body.addWidget(self.session_selector)
        self.session_details = QLabel()
        self.session_details.setObjectName("muted")
        self.session_details.setWordWrap(True)
        self.body.addWidget(self.session_details)
        description = event.description
        if len(description) > 60:
            description = f"{description[:60]}…"
        self.body.addWidget(make_text_label(description, muted=True))

        self.ticket_selector = QComboBox()
        self.footer.addWidget(self.ticket_selector, stretch=1)
        self.register_button = QPushButton("立即报名")
        self.register_button.setProperty("variant", "primary")
        self.footer.addWidget(self.register_button)
        self._load_tickets()

    def _load_tickets(self, *_: object) -> None:
        session_id = self.session_selector.currentData()
        session = next(item for item in self.sessions if item.session_id == session_id)
        self.session_details.setText(
            f"{format_datetime(session.start_time)} — "
            f"{format_datetime(session.end_time)}\n{session.location}"
        )
        tickets = self.tickets_by_session.get(session_id, [])
        self.ticket_selector.clear()
        for ticket in tickets:
            remaining = ticket.capacity - ticket.registered_count
            self.ticket_selector.addItem(
                f"{ticket.name} · 剩余 {remaining}/{ticket.capacity}",
                ticket.ticket_type_id,
            )
        self.register_button.setText(
            "加入候补"
            if tickets
            and all(ticket.registered_count >= ticket.capacity for ticket in tickets)
            else "立即报名"
        )


class EventDetailsDialog(QDialog):
    def __init__(
        self,
        event: Event,
        sessions: list[EventSession],
        tickets_by_session: dict[int, list[TicketType]],
    ) -> None:
        super().__init__()
        self.setWindowTitle(event.title)
        self.resize(650, 560)
        layout = QVBoxLayout(self)
        layout.addWidget(PageHeader(event.title, f"共 {len(sessions)} 个场次"))
        session_details = []
        for session in sessions:
            tickets = tickets_by_session.get(session.session_id, [])
            session_details.append(
                f"【{session.name}】\n"
                f"时间：{format_datetime(session.start_time)} — "
                f"{format_datetime(session.end_time)}\n"
                f"地点：{session.location}\n"
                f"报名截止：{format_datetime(session.registration_deadline)}\n"
                + "\n".join(
                    f"  {ticket.name}：{ticket.registered_count}/{ticket.capacity}"
                    for ticket in tickets
                )
            )
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setPlainText(
            f"活动简介\n{event.description}\n\n"
            f"联系方式\n{event.contact}\n\n" + "\n\n".join(session_details)
        )
        layout.addWidget(details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class BrowseEventsPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.events: list[Event] = []
        self.cards: list[EventCard] = []
        self.categories = {}
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.addWidget(PageHeader("校园活动", "发现感兴趣的活动，选择票种后即可报名"))
        filters = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索活动名称、地点或简介")
        self.search_input.textChanged.connect(self._rebuild_cards)
        filters.addWidget(self.search_input, stretch=1)
        self.category_filter = QComboBox()
        self.category_filter.addItem("全部分类", None)
        self.category_filter.currentIndexChanged.connect(self._rebuild_cards)
        filters.addWidget(self.category_filter)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        filters.addWidget(refresh)
        layout.addLayout(filters)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll_content = QWidget()
        self.grid = QGridLayout(self.scroll_content)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(16)
        self.scroll.setWidget(self.scroll_content)
        layout.addWidget(self.scroll, stretch=1)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.events = self.context.events.list_published()
            categories = self.context.categories.list_all()
        except TicketingError as error:
            show_error(self, error)
            return
        self.categories = {
            category.category_id: category.name for category in categories
        }
        current_category = self.category_filter.currentData()
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("全部分类", None)
        for category in categories:
            self.category_filter.addItem(category.name, category.category_id)
        index = self.category_filter.findData(current_category)
        self.category_filter.setCurrentIndex(max(0, index))
        self.category_filter.blockSignals(False)
        self._rebuild_cards()

    def _rebuild_cards(self, *_: object) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                widget = item.widget()
                widget.hide()
                widget.deleteLater()
        self.cards.clear()
        query = self.search_input.text().strip().casefold()
        category_id = self.category_filter.currentData()
        visible = [
            event
            for event in self.events
            if (category_id is None or event.category_id == category_id)
            and (
                not query
                or query
                in f"{event.title} {event.location} {event.description}".casefold()
            )
        ]
        if not visible:
            empty = QLabel("没有符合条件的已发布活动")
            empty.setObjectName("muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.grid.addWidget(empty, 0, 0, 1, 2)
            return
        event_service = self.context.events
        for event in visible:
            try:
                sessions = [
                    session
                    for session in event_service.list_sessions(event.event_id)
                    if session.status is SessionStatus.SCHEDULED
                ]
                tickets_by_session = {
                    session.session_id: event_service.list_ticket_types_for_session(
                        session.session_id
                    )
                    for session in sessions
                }
            except TicketingError as error:
                show_error(self, error)
                continue
            if not sessions:
                continue
            card = EventCard(
                event,
                self.categories.get(event.category_id, "校园活动"),
                sessions,
                tickets_by_session,
            )
            card.register_button.clicked.connect(
                lambda _=False, current=card: self._register(current)
            )
            details = QPushButton("查看详情")
            details.clicked.connect(
                lambda _=False, current=card: self._show_details(current)
            )
            card.body.addWidget(details, alignment=Qt.AlignmentFlag.AlignLeft)
            index = len(self.cards)
            self.cards.append(card)
            self.grid.addWidget(card, index // 2, index % 2)
        self.grid.setRowStretch(len(self.cards) // 2 + 1, 1)

    def _register(self, card: EventCard) -> None:
        ticket_type_id = card.ticket_selector.currentData()
        if ticket_type_id is None:
            QMessageBox.warning(self, "无可用票种", "该活动暂时没有可报名的票种")
            return
        try:
            registration = self.context.registrations.register(
                self.context.user_id,
                ticket_type_id,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        message = (
            f"已加入候补，队列位置：{registration.queue_position}"
            if registration.status is RegistrationStatus.WAITLISTED
            else "报名成功，签到票券已生成"
        )
        show_info(self, message)
        self.refresh()

    def _show_details(self, card: EventCard) -> None:
        EventDetailsDialog(
            card.activity,
            card.sessions,
            card.tickets_by_session,
        ).exec()


class RegistrationCard(TicketCard):
    def __init__(
        self,
        registration: Registration,
        event: Event,
        session: EventSession,
        ticket: TicketType,
    ) -> None:
        super().__init__()
        self.registration = registration
        self.setMinimumHeight(220)
        header = QHBoxLayout()
        category = StatusBadge(ticket.name, "neutral")
        header.addWidget(category)
        header.addStretch()
        tone = {
            RegistrationStatus.CONFIRMED: "success",
            RegistrationStatus.WAITLISTED: "warning",
            RegistrationStatus.CANCELLED: "neutral",
            RegistrationStatus.CHECKED_IN: "success",
            RegistrationStatus.ABSENT: "danger",
        }[registration.status]
        header.addWidget(
            StatusBadge(REGISTRATION_STATUS_TEXT[registration.status], tone)
        )
        self.body.addLayout(header)
        title = QLabel(event.title)
        title.setObjectName("cardTitle")
        title.setWordWrap(True)
        self.body.addWidget(title)
        queue = (
            f" · 候补第 {registration.queue_position} 位"
            if registration.status is RegistrationStatus.WAITLISTED
            else ""
        )
        self.body.addWidget(
            make_text_label(
                f"{session.name} · {ticket.name}{queue}\n"
                f"场次时间：{format_datetime(session.start_time)}\n"
                f"场次地点：{session.location}\n"
                f"报名时间：{format_datetime(registration.registered_at)}",
                muted=True,
            )
        )
        self.cancel_button = QPushButton(
            "取消报名"
            if registration.status is RegistrationStatus.CONFIRMED
            else "取消候补"
        )
        self.cancel_button.setProperty("variant", "danger")
        self.ticket_button = QPushButton("出示签到票券")
        self.ticket_button.setProperty("variant", "primary")
        self.footer.addStretch()
        self.footer.addWidget(self.cancel_button)
        self.footer.addWidget(self.ticket_button)
        active = registration.status in (
            RegistrationStatus.CONFIRMED,
            RegistrationStatus.WAITLISTED,
        )
        self.cancel_button.setVisible(active)
        self.ticket_button.setVisible(
            registration.status is RegistrationStatus.CONFIRMED
        )


class MyRegistrationsPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.items: list[Registration] = []
        self.cards: list[RegistrationCard] = []
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.addWidget(PageHeader("我的报名", "报名、候补和签到票券都保存在这里"))
        refresh = QPushButton("刷新记录")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh, alignment=Qt.AlignmentFlag.AlignRight)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll_content = QWidget()
        self.cards_layout = QVBoxLayout(self.scroll_content)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(16)
        self.scroll.setWidget(self.scroll_content)
        layout.addWidget(self.scroll, stretch=1)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.items = self.context.registrations.list_for_user(self.context.user_id)
        except TicketingError as error:
            show_error(self, error)
            return
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget() is not None:
                widget = item.widget()
                widget.hide()
                widget.deleteLater()
        self.cards.clear()
        for registration in self.items:
            event = self.context.events.get_event(registration.event_id)
            session = self.context.events.get_session(registration.session_id)
            ticket = next(
                item
                for item in self.context.events.list_ticket_types_for_session(
                    session.session_id
                )
                if item.ticket_type_id == registration.ticket_type_id
            )
            card = RegistrationCard(registration, event, session, ticket)
            card.cancel_button.clicked.connect(
                lambda _=False, current=registration: self._cancel(current)
            )
            card.ticket_button.clicked.connect(
                lambda _=False, current=registration: self._show_ticket(current)
            )
            self.cards.append(card)
            self.cards_layout.addWidget(card)
        if not self.items:
            empty = QLabel("还没有报名记录，去校园活动页看看吧")
            empty.setObjectName("muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cards_layout.addWidget(empty)
        self.cards_layout.addStretch()

    def _cancel(self, registration: Registration) -> None:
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

    def _show_ticket(self, registration: Registration) -> None:
        DynamicTicketDialog(self.context, registration).exec()


class OrganizerApplicationPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.addWidget(PageHeader("组织者资质", "通过审核后即可创建、发布并管理活动"))
        form_card = Card()
        if Role.ORGANIZER in context.current_user.roles:
            form_card.layout.addWidget(
                StatusBadge("组织者权限已开通", "success"),
                alignment=Qt.AlignmentFlag.AlignLeft,
            )
        form_card.layout.addWidget(QLabel("申请材料"))
        self.material = QPlainTextEdit()
        self.material.setPlaceholderText("说明组织经验、所属社团或其他资质")
        self.material.setMaximumHeight(140)
        form_card.layout.addWidget(self.material)
        submit = QPushButton("提交申请")
        submit.setProperty("variant", "primary")
        submit.clicked.connect(self._submit)
        form_card.layout.addWidget(submit, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addWidget(form_card)
        layout.addWidget(QLabel("申请记录"))
        self.table = make_table(("ID", "材料", "状态", "审核意见", "提交时间"))
        layout.addWidget(self.table, stretch=1)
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
