from PySide6.QtWidgets import (
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.ui.common import (
    format_datetime,
    make_table,
    selected_id,
    set_cell,
    show_error,
)


class NotificationsPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        layout = QVBoxLayout(self)
        self.table = make_table(("ID", "内容", "时间", "状态"))
        layout.addWidget(self.table)
        controls = QHBoxLayout()
        mark_read = QPushButton("标记已读")
        mark_read.clicked.connect(self._mark_read)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(mark_read)
        controls.addWidget(refresh)
        layout.addLayout(controls)
        self.refresh()

    def refresh(self) -> None:
        try:
            notifications = self.context.notifications.list_for_user(
                self.context.user_id
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.table.setRowCount(len(notifications))
        for row, notification in enumerate(notifications):
            values = (
                notification.notification_id,
                notification.content,
                format_datetime(notification.created_at),
                "已读" if notification.read_status else "未读",
            )
            for column, value in enumerate(values):
                set_cell(self.table, row, column, value)
        if notifications:
            self.table.selectRow(0)

    def _mark_read(self) -> None:
        notification_id = selected_id(self.table)
        if notification_id is None:
            QMessageBox.warning(self, "未选择", "请先选择通知")
            return
        try:
            self.context.notifications.mark_read(
                self.context.user_id,
                notification_id,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.refresh()
