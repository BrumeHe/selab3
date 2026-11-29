from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.models.entities import EventSession
from ticketing.ui.common import (
    format_datetime,
    make_table,
    set_cell,
    show_error,
    show_info,
)
from ticketing.ui.widgets import Card, PageHeader, StatusBadge


class StaffPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.sessions: list[EventSession] = []
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(
            PageHeader("验票工作台", "选择负责的场次，输入参与者的动态签到码")
        )

        hero = QFrame()
        hero.setObjectName("staffHero")
        hero_layout = QVBoxLayout(hero)
        title = QLabel("动态验票")
        title.setObjectName("staffHeroTitle")
        subtitle = QLabel("签名、有效期、场次权限和报名状态将由系统统一校验")
        subtitle.setObjectName("staffHeroText")
        hero_layout.addWidget(title)
        hero_layout.addWidget(subtitle)
        layout.addWidget(hero)

        events_card = Card()
        events_card.layout.addWidget(QLabel("分配给我的活动场次"))
        self.table = make_table(("ID", "活动", "场次", "开始时间", "地点"))
        self.table.setMaximumHeight(220)
        events_card.layout.addWidget(self.table)
        refresh = QPushButton("刷新场次")
        refresh.clicked.connect(self.refresh)
        events_card.layout.addWidget(refresh)
        layout.addWidget(events_card)

        verify_card = Card()
        verify_card.layout.addWidget(QLabel("参与者动态签到码"))
        self.code = QLineEdit()
        self.code.setPlaceholderText("输入或粘贴完整动态码")
        self.code.returnPressed.connect(self._redeem)
        verify_card.layout.addWidget(self.code)
        controls = QHBoxLayout()
        redeem = QPushButton("立即验票核销")
        redeem.setProperty("variant", "primary")
        redeem.clicked.connect(self._redeem)
        paste = QPushButton("粘贴签到码")
        paste.clicked.connect(self._paste)
        controls.addWidget(paste)
        controls.addWidget(redeem)
        verify_card.layout.addLayout(controls)
        result_row = QHBoxLayout()
        self.result_badge = StatusBadge("等待验票", "neutral")
        self.result = QLabel("请选择场次并输入动态码")
        self.result.setWordWrap(True)
        result_row.addWidget(self.result_badge)
        result_row.addWidget(self.result, stretch=1)
        verify_card.layout.addLayout(result_row)
        layout.addWidget(verify_card)
        layout.addStretch()
        self.refresh()

    def refresh(self) -> None:
        try:
            self.sessions = self.context.check_in.list_assigned_sessions(
                self.context.user_id
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(self.sessions))
        for row, session in enumerate(self.sessions):
            event = self.context.events.get_event(session.event_id)
            for column, value in enumerate(
                (
                    session.session_id,
                    event.title,
                    session.name,
                    format_datetime(session.start_time),
                    session.location,
                )
            ):
                set_cell(self.table, row, column, value)
        if self.sessions:
            self.table.selectRow(0)

    def _selected_session(self) -> EventSession | None:
        row = self.table.currentRow()
        return self.sessions[row] if 0 <= row < len(self.sessions) else None

    def _redeem(self) -> None:
        session = self._selected_session()
        if session is None:
            QMessageBox.warning(self, "未选择", "请先选择检票场次")
            return
        try:
            registration = self.context.check_in.redeem(
                self.context.user_id,
                session.session_id,
                self.code.text(),
            )
        except TicketingError as error:
            self._set_result("验票失败", str(error), "danger")
            show_error(self, error)
            return
        self.code.clear()
        self._set_result(
            "验票通过",
            f"场次“{session.name}”的报名记录 {registration.registration_id} 已核销",
            "success",
        )
        show_info(self, "验票核销成功")

    def _set_result(self, title: str, detail: str, tone: str) -> None:
        self.result_badge.setText(title)
        self.result_badge.setProperty("tone", tone)
        self.result_badge.style().unpolish(self.result_badge)
        self.result_badge.style().polish(self.result_badge)
        self.result.setText(detail)

    def _paste(self) -> None:
        self.code.setText(QApplication.clipboard().text())
