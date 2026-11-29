from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFrame,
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
        self.setWindowTitle("CampusPass · 活动票务与报名系统")
        self.resize(1280, 840)
        self.setMinimumSize(1100, 740)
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
        user = context.current_user
        roles = "、".join(ROLE_NAMES[role] for role in user.roles)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(20, 28, 20, 22)
        sidebar_layout.setSpacing(8)
        brand = QLabel("CampusPass")
        brand.setObjectName("sidebarBrand")
        subtitle = QLabel("校园活动通行证")
        subtitle.setObjectName("sidebarSubtitle")
        sidebar_layout.addWidget(brand)
        sidebar_layout.addWidget(subtitle)
        sidebar_layout.addSpacing(24)

        self.navigation = QListWidget()
        self.navigation.setObjectName("navigation")
        sidebar_layout.addWidget(self.navigation, stretch=1)
        avatar = QLabel(user.name[:1])
        avatar.setStyleSheet(
            "background: #E4F3EE; color: #0E7A66; border-radius: 18px;"
            "font-size: 17px; font-weight: 700; padding: 8px;"
        )
        avatar.setFixedSize(38, 38)
        user_row = QHBoxLayout()
        user_row.addWidget(avatar)
        user_details = QVBoxLayout()
        user_details.setSpacing(1)
        user_details.addWidget(QLabel(user.name))
        role_label = QLabel(roles)
        role_label.setObjectName("sidebarSubtitle")
        user_details.addWidget(role_label)
        user_row.addLayout(user_details)
        sidebar_layout.addLayout(user_row)
        outer.addWidget(sidebar)

        content = QFrame()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        topbar = QFrame()
        topbar.setObjectName("topbar")
        topbar_layout = QHBoxLayout(topbar)
        topbar_layout.setContentsMargins(28, 16, 28, 16)
        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        topbar_layout.addWidget(self.page_title)
        topbar_layout.addStretch()
        topbar_layout.addWidget(QLabel(f"{user.name} · {user.username}"))
        logout = QPushButton("退出登录")
        logout.setProperty("variant", "danger")
        logout.clicked.connect(self._logout)
        topbar_layout.addWidget(logout)
        content_layout.addWidget(topbar)

        page_container = QFrame()
        page_layout = QVBoxLayout(page_container)
        page_layout.setContentsMargins(24, 22, 24, 24)
        self.pages = QStackedWidget()
        page_layout.addWidget(self.pages)
        content_layout.addWidget(page_container, stretch=1)
        outer.addWidget(content, stretch=1)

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
        self.page_title.setText(self.navigation.item(row).text())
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
