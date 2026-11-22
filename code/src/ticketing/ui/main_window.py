from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.models.entities import User
from ticketing.models.enums import Role
from ticketing.ui.admin import AdminPage
from ticketing.ui.common import show_error
from ticketing.ui.login import LoginPage
from ticketing.ui.notifications import NotificationsPage
from ticketing.ui.organizer import OrganizerPage
from ticketing.ui.participant import ParticipantPage
from ticketing.ui.staff import StaffPage

ROLE_NAMES = {
    Role.PARTICIPANT: "参与者",
    Role.ORGANIZER: "组织者",
    Role.CHECK_IN_STAFF: "检票人员",
    Role.ADMIN: "管理员",
}


class MainWindow(QMainWindow):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.workspace: Workspace | None = None
        self.setWindowTitle("活动票务与报名系统")
        self.resize(1200, 800)
        self.setMinimumSize(1000, 700)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.login_page = LoginPage(context)
        self.login_page.login_succeeded.connect(self.show_workspace)
        self.stack.addWidget(self.login_page)
        self.stack.setCurrentWidget(self.login_page)

    def show_workspace(self, user: User) -> None:
        self.context.current_user = user
        if self.workspace is not None:
            self.stack.removeWidget(self.workspace)
            self.workspace.deleteLater()
        self.workspace = Workspace(self.context)
        self.stack.addWidget(self.workspace)
        self.stack.setCurrentWidget(self.workspace)

    def logout(self) -> None:
        self.context.current_user = None
        self.stack.setCurrentWidget(self.login_page)
        if self.workspace is not None:
            self.stack.removeWidget(self.workspace)
            self.workspace.deleteLater()
            self.workspace = None


class Workspace(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        outer = QVBoxLayout(self)
        header = QHBoxLayout()
        user = context.current_user
        roles = "、".join(ROLE_NAMES[role] for role in user.roles)
        header.addWidget(QLabel(f"{user.name}（{user.username}）｜{roles}"))
        header.addStretch()
        logout = QPushButton("退出登录")
        logout.clicked.connect(self._logout)
        header.addWidget(logout)
        outer.addLayout(header)

        content = QHBoxLayout()
        self.navigation = QListWidget()
        self.navigation.setMaximumWidth(180)
        self.pages = QStackedWidget()
        content.addWidget(self.navigation)
        content.addWidget(self.pages, stretch=1)
        outer.addLayout(content)

        if Role.PARTICIPANT in user.roles:
            self._add_page("参与者", ParticipantPage(context))
        if Role.ORGANIZER in user.roles:
            self._add_page("组织者", OrganizerPage(context))
        if Role.CHECK_IN_STAFF in user.roles:
            self._add_page("检票人员", StaffPage(context))
        if Role.ADMIN in user.roles:
            self._add_page("管理员", AdminPage(context))
        self._add_page("站内通知", NotificationsPage(context))
        self.navigation.currentRowChanged.connect(self._change_page)
        self.navigation.setCurrentRow(0)

        self.timer = QTimer(self)
        self.timer.setInterval(30000)
        self.timer.timeout.connect(self._scheduled_tasks)
        self.timer.start()
        self._scheduled_tasks()

    def _add_page(self, title: str, page: QWidget) -> None:
        self.navigation.addItem(title)
        self.pages.addWidget(page)

    def _change_page(self, row: int) -> None:
        self.pages.setCurrentIndex(row)
        page = self.pages.currentWidget()
        if hasattr(page, "refresh"):
            page.refresh()

    def _scheduled_tasks(self) -> None:
        try:
            self.context.events.end_due_events()
        except TicketingError as error:
            show_error(self, error)
            return
        page = self.pages.currentWidget()
        if hasattr(page, "refresh"):
            page.refresh()

    def _logout(self) -> None:
        self.window().logout()
