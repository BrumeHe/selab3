from PySide6.QtWidgets import (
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
from ticketing.models.entities import Event
from ticketing.ui.common import (
    format_datetime,
    make_table,
    set_cell,
    show_error,
    show_info,
)


class StaffPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.events: list[Event] = []
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("分配给我的检票活动"))
        self.table = make_table(("ID", "活动", "开始时间", "结束时间", "地点"))
        layout.addWidget(self.table)
        refresh = QPushButton("刷新活动")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh)
        layout.addWidget(QLabel("参与者动态签到码"))
        self.code = QLineEdit()
        self.code.setPlaceholderText("输入或粘贴参与者出示的动态码")
        self.code.returnPressed.connect(self._redeem)
        layout.addWidget(self.code)
        controls = QHBoxLayout()
        redeem = QPushButton("验票核销")
        redeem.clicked.connect(self._redeem)
        paste = QPushButton("粘贴")
        paste.clicked.connect(self._paste)
        controls.addWidget(redeem)
        controls.addWidget(paste)
        layout.addLayout(controls)
        self.result = QLabel("请选择活动并输入动态码")
        self.result.setWordWrap(True)
        layout.addWidget(self.result)
        self.refresh()

    def refresh(self) -> None:
        try:
            self.events = self.context.check_in.list_assigned_events(
                self.context.user_id
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(self.events))
        for row, event in enumerate(self.events):
            values = (
                event.event_id,
                event.title,
                format_datetime(event.start_time),
                format_datetime(event.end_time),
                event.location,
            )
            for column, value in enumerate(values):
                set_cell(self.table, row, column, value)
        if self.events:
            self.table.selectRow(0)

    def _selected_event(self) -> Event | None:
        row = self.table.currentRow()
        return self.events[row] if 0 <= row < len(self.events) else None

    def _redeem(self) -> None:
        event = self._selected_event()
        if event is None:
            QMessageBox.warning(self, "未选择", "请先选择检票活动")
            return
        try:
            registration = self.context.check_in.redeem(
                self.context.user_id,
                event.event_id,
                self.code.text(),
            )
        except TicketingError as error:
            self.result.setText(f"验票失败：{error}")
            show_error(self, error)
            return
        self.code.clear()
        self.result.setText(f"验票成功，报名记录 ID：{registration.registration_id}")
        show_info(self, "验票核销成功")

    def _paste(self) -> None:
        from PySide6.QtWidgets import QApplication

        self.code.setText(QApplication.clipboard().text())
