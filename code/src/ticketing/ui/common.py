from datetime import UTC, datetime

from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateTimeEdit,
    QHeaderView,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from ticketing.models.enums import (
    AccountStatus,
    ApplicationStatus,
    EventStatus,
    RegistrationStatus,
)

EVENT_STATUS_TEXT = {
    EventStatus.DRAFT: "草稿",
    EventStatus.PENDING_REVIEW: "待审核",
    EventStatus.PUBLISHED: "已发布",
    EventStatus.REJECTED: "已驳回",
    EventStatus.CANCELLED: "已取消",
    EventStatus.ENDED: "已结束",
}
REGISTRATION_STATUS_TEXT = {
    RegistrationStatus.CONFIRMED: "报名成功",
    RegistrationStatus.WAITLISTED: "候补中",
    RegistrationStatus.CANCELLED: "已取消",
    RegistrationStatus.CHECKED_IN: "已签到",
    RegistrationStatus.ABSENT: "缺席",
}
APPLICATION_STATUS_TEXT = {
    ApplicationStatus.PENDING: "待审核",
    ApplicationStatus.APPROVED: "已通过",
    ApplicationStatus.REJECTED: "已驳回",
}
ACCOUNT_STATUS_TEXT = {
    AccountStatus.ACTIVE: "正常",
    AccountStatus.DISABLED: "已禁用",
}


def make_table(headers: tuple[str, ...]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return table


def set_cell(table: QTableWidget, row: int, column: int, value: object) -> None:
    table.setItem(row, column, QTableWidgetItem(str(value)))


def selected_id(table: QTableWidget) -> int | None:
    row = table.currentRow()
    if row < 0 or table.item(row, 0) is None:
        return None
    return int(table.item(row, 0).text())


def format_datetime(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.astimezone().strftime("%Y-%m-%d %H:%M")


def utc_from_editor(editor: QDateTimeEdit) -> datetime:
    return datetime.fromtimestamp(editor.dateTime().toSecsSinceEpoch(), UTC)


def set_editor_datetime(editor: QDateTimeEdit, value: datetime) -> None:
    editor.setDateTime(
        QDateTime.fromSecsSinceEpoch(int(value.timestamp())).toLocalTime()
    )


def show_error(parent: QWidget, error: Exception) -> None:
    QMessageBox.critical(parent, "操作失败", str(error))


def show_info(parent: QWidget, message: str) -> None:
    QMessageBox.information(parent, "操作成功", message)
