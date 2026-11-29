import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ticketing.app import TicketingApp
from ticketing.bootstrap import (
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    initialize_application,
)
from ticketing.context import ApplicationContext
from ticketing.database import Database


def test_admin_login_creates_role_workspace(
    qapp: QApplication,
    database: Database,
) -> None:
    initialize_application(database)
    context = ApplicationContext(database)
    window = TicketingApp(context)
    window.login_page.login_username.setText(DEFAULT_ADMIN_USERNAME)
    window.login_page.login_password.setText(DEFAULT_ADMIN_PASSWORD)

    window.login_page._login()

    assert window.windowTitle() == "CampusPass · 活动票务与报名系统"
    assert window.workspace is not None
    navigation = window.workspace.navigation
    assert navigation.item(0).text() == "管理员"
    assert navigation.item(navigation.count() - 1).text() == "站内通知"

    window.logout()
    assert context.current_user is None
    window.close()
