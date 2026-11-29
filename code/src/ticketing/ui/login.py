from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QHBoxLayout,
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
        self.login_username = QLineEdit()
        self.login_password = QLineEdit()
        self.register_student_id = QLineEdit()
        self.register_username = QLineEdit()
        self.register_name = QLineEdit()
        self.register_password = QLineEdit()
        self.setObjectName("loginRoot")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._create_brand_panel(), stretch=5)
        outer.addWidget(self._create_form_panel(), stretch=6)

    def _create_brand_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("loginBrand")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(64, 56, 64, 56)
        layout.addStretch()
        brand = QLabel("CAMPUSPASS")
        brand.setObjectName("loginBrandName")
        layout.addWidget(brand)
        title = QLabel("一张票根，连接每次校园相遇")
        title.setObjectName("loginBrandTitle")
        title.setWordWrap(True)
        layout.addWidget(title)
        description = QLabel(
            "浏览活动、报名候补、动态签到。\n让参与和组织都清晰、可靠、从容。"
        )
        description.setObjectName("loginBrandText")
        description.setWordWrap(True)
        layout.addWidget(description)
        layout.addSpacing(32)
        features = QLabel("活动发现   /   候补递补   /   动态票券")
        features.setObjectName("loginBrandText")
        layout.addWidget(features)
        layout.addStretch()
        footer = QLabel("青绿票根 · 校园活动通行证")
        footer.setObjectName("loginBrandText")
        layout.addWidget(footer)
        return panel

    def _create_form_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("loginForm")
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(56, 40, 56, 40)
        outer.addStretch()
        eyebrow = QLabel("CAMPUS ACTIVITY")
        eyebrow.setObjectName("loginEyebrow")
        outer.addWidget(eyebrow)
        title = QLabel("欢迎使用 CampusPass")
        title.setObjectName("loginTitle")
        outer.addWidget(title)
        subtitle = QLabel("登录或创建账号，开始你的校园活动旅程")
        subtitle.setObjectName("muted")
        outer.addWidget(subtitle)
        outer.addSpacing(24)

        self.tabs = QTabWidget()
        self.tabs.setMaximumWidth(480)
        self.tabs.addTab(self._create_login_tab(), "登录")
        self.tabs.addTab(self._create_register_tab(), "注册")
        outer.addWidget(self.tabs)
        outer.addStretch()
        return panel

    def _create_login_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 16, 0, 0)
        form = QFormLayout()
        form.setSpacing(16)
        self.login_username.setPlaceholderText("请输入用户名")
        self.login_password.setPlaceholderText("请输入密码")
        self.login_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.login_password.returnPressed.connect(self._login)
        form.addRow("用户名", self.login_username)
        form.addRow("密码", self.login_password)
        layout.addLayout(form)
        layout.addSpacing(12)
        button = QPushButton("登录")
        button.setProperty("variant", "primary")
        button.clicked.connect(self._login)
        layout.addWidget(button)
        hint = QLabel("首次运行管理员：admin / Admin123!")
        hint.setObjectName("muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        return tab

    def _create_register_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 16, 0, 0)
        form = QFormLayout()
        form.setSpacing(12)
        self.register_password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("学号或工号", self.register_student_id)
        form.addRow("用户名", self.register_username)
        form.addRow("姓名", self.register_name)
        form.addRow("密码（至少 8 位）", self.register_password)
        layout.addLayout(form)
        layout.addSpacing(8)
        button = QPushButton("创建参与者账号")
        button.setProperty("variant", "primary")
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
