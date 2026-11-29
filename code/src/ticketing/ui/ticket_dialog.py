from datetime import UTC, datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.models.entities import Registration
from ticketing.ui.common import format_datetime
from ticketing.ui.theme import PRIMARY_DARK
from ticketing.ui.widgets import StatusBadge, TicketCard


class DynamicTicketDialog(QDialog):
    def __init__(
        self,
        context: ApplicationContext,
        registration: Registration,
    ) -> None:
        super().__init__()
        self.context = context
        self.registration = registration
        self.session = context.events.get_session(registration.session_id)
        self.activity = context.events.get_event(self.session.event_id)
        self.ticket_type = next(
            ticket
            for ticket in context.events.list_ticket_types_for_session(
                self.session.session_id
            )
            if ticket.ticket_type_id == registration.ticket_type_id
        )
        self.setObjectName("ticketDialog")
        self.setWindowTitle("CampusPass · 动态签到票券")
        self.setMinimumSize(560, 650)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 30)
        outer.setSpacing(16)
        title = QLabel("动态签到票券")
        title.setObjectName("ticketDialogTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(title)
        subtitle = QLabel("入场时向检票人员出示，签到码每 30 秒自动更新")
        subtitle.setObjectName("ticketDialogText")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(subtitle)

        self.ticket_card = TicketCard(notch_color=PRIMARY_DARK)
        event_title = QLabel(self.activity.title)
        event_title.setObjectName("cardTitle")
        event_title.setWordWrap(True)
        self.ticket_card.body.addWidget(event_title)
        badge_row = QHBoxLayout()
        badge_row.addWidget(StatusBadge(self.ticket_type.name, "success"))
        badge_row.addStretch()
        self.ticket_card.body.addLayout(badge_row)
        event_details = QLabel(
            f"{self.session.name} · {format_datetime(self.session.start_time)}\n"
            f"{self.session.location}\n"
            f"{context.current_user.name} · {context.current_user.student_id}"
        )
        event_details.setWordWrap(True)
        self.ticket_card.body.addWidget(event_details)
        self.code_display = QLineEdit()
        self.code_display.setReadOnly(True)
        self.code_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code_display.setStyleSheet(
            "font-family: monospace; font-size: 12px; font-weight: 700;"
        )
        self.ticket_card.body.addWidget(self.code_display)
        self.countdown = QLabel()
        self.countdown.setObjectName("muted")
        self.ticket_card.footer.addWidget(self.countdown, stretch=1)
        copy = QPushButton("复制签到码")
        copy.setProperty("variant", "accent")
        copy.clicked.connect(self._copy)
        self.ticket_card.footer.addWidget(copy)
        outer.addWidget(self.ticket_card, stretch=1)

        back = QPushButton("返回我的报名")
        back.setProperty("variant", "ghost")
        back.clicked.connect(self.accept)
        outer.addWidget(back)
        self._refresh_code()
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._refresh_code)
        self.timer.start()

    def _refresh_code(self) -> None:
        try:
            dynamic = self.context.check_in.generate_dynamic_code(
                self.context.user_id,
                self.registration.registration_id,
            )
        except TicketingError as error:
            self.countdown.setText(str(error))
            return
        self.code_display.setText(dynamic.code)
        self.code_display.setCursorPosition(0)
        remaining = max(
            0,
            int((dynamic.expires_at - datetime.now(UTC)).total_seconds()),
        )
        self.countdown.setText(f"每 30 秒更新 · {remaining} 秒后刷新")

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.code_display.text())
        self.countdown.setText("签到码已复制，请交给检票人员核销")
