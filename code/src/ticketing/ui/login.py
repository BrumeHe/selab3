from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.ui.common import show_error


class LoginPage(QWidget):
    login_succeeded = Signal(object)

    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        outer = QVBoxLayout(self)
        outer.addStretch()
        title = QLabel("活动票务与报名系统")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = title.font()
        font.setPointSize(24)
        font.setBold(True)
        title.setFont(font)
        outer.addWidget(title)

        self.tabs = QTabWidget()
        self.tabs.setMaximumWidth(480)
        self.tabs.addTab(self._create_login_tab(), "登录")
        self.tabs.addTab(self._create_register_tab(), "注册")
        outer.addWidget(self.tabs, alignment=Qt.AlignmentFlag.AlignCenter)
        outer.addStretch()

    def _create_login_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        form = QFormLayout()
        self.login_username = QLineEdit()
        self.login_password = QLineEdit()
        self.login_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.login_password.returnPressed.connect(self._login)
        form.addRow("用户名", self.login_username)
        form.addRow("密码", self.login_password)
        layout.addLayout(form)
        button = QPushButton("登录")
        button.clicked.connect(self._login)
        layout.addWidget(button)
        hint = QLabel("首次运行管理员：admin / Admin123!")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        return tab

    def _create_register_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        form = QFormLayout()
        self.register_student_id = QLineEdit()
        self.register_username = QLineEdit()
        self.register_name = QLineEdit()
        self.register_password = QLineEdit()
        self.register_password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("学号或工号", self.register_student_id)
        form.addRow("用户名", self.register_username)
        form.addRow("姓名", self.register_name)
        form.addRow("密码（至少 8 位）", self.register_password)
        layout.addLayout(form)
        button = QPushButton("注册")
        button.clicked.connect(self._register)
        layout.addWidget(button)
        return tab

    def _login(self) -> None:
        try:
            user = self.context.auth.login(
                self.login_username.text(),
                self.login_password.text(),
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.login_password.clear()
        self.login_succeeded.emit(user)

    def _register(self) -> None:
        try:
            user = self.context.auth.register(
                self.register_student_id.text(),
                self.register_username.text(),
                self.register_password.text(),
                self.register_name.text(),
            )
        except TicketingError as error:
            show_error(self, error)
            return
        QMessageBox.information(self, "注册成功", "账号已创建，请登录")
        self.login_username.setText(user.username)
        self.tabs.setCurrentIndex(0)
        self.register_student_id.clear()
        self.register_username.clear()
        self.register_name.clear()
        self.register_password.clear()
