from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ticketing.context import ApplicationContext
from ticketing.errors import TicketingError
from ticketing.models.entities import Notification
from ticketing.ui.common import format_datetime, show_error
from ticketing.ui.widgets import Card, PageHeader, StatusBadge, make_text_label


class NotificationCard(Card):
    def __init__(self, notification: Notification) -> None:
        super().__init__()
        self.notification = notification
        header = QHBoxLayout()
        title = QLabel(self._title())
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(
            StatusBadge(
                "未读" if not notification.read_status else "已读",
                "warning" if not notification.read_status else "neutral",
            )
        )
        self.layout.addLayout(header)
        self.layout.addWidget(make_text_label(notification.content))
        footer = QHBoxLayout()
        footer.addWidget(
            make_text_label(format_datetime(notification.created_at), muted=True)
        )
        footer.addStretch()
        self.mark_read_button = QPushButton("标记已读")
        self.mark_read_button.setVisible(not notification.read_status)
        footer.addWidget(self.mark_read_button)
        self.layout.addLayout(footer)

    def _title(self) -> str:
        titles = {
            "ORGANIZER_APPLICATION": "资质审核结果",
            "EVENT_REVIEW": "活动审核结果",
            "REGISTRATION_PROMOTED": "候补递补成功",
            "EVENT_CANCELLED": "活动取消",
            "GENERAL": "系统通知",
        }
        return titles[self.notification.type.value]


class NotificationsPage(QWidget):
    def __init__(self, context: ApplicationContext) -> None:
        super().__init__()
        self.context = context
        self.cards: list[NotificationCard] = []
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.addWidget(PageHeader("站内通知", "审核、递补和活动变化会及时出现在这里"))
        refresh = QPushButton("刷新通知")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh, alignment=Qt.AlignmentFlag.AlignRight)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        content = QWidget()
        self.cards_layout = QVBoxLayout(content)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(12)
        self.scroll.setWidget(content)
        layout.addWidget(self.scroll, stretch=1)
        self.refresh()

    def refresh(self) -> None:
        try:
            notifications = self.context.notifications.list_for_user(
                self.context.user_id
            )
        except TicketingError as error:
            show_error(self, error)
            return
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget() is not None:
                widget = item.widget()
                widget.hide()
                widget.deleteLater()
        self.cards.clear()
        for notification in notifications:
            card = NotificationCard(notification)
            card.mark_read_button.clicked.connect(
                lambda _=False, current=notification: self._mark_read(current)
            )
            self.cards.append(card)
            self.cards_layout.addWidget(card)
        if not notifications:
            empty = QLabel("暂时没有通知")
            empty.setObjectName("muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cards_layout.addWidget(empty)
        self.cards_layout.addStretch()

    def _mark_read(self, notification: Notification) -> None:
        try:
            self.context.notifications.mark_read(
                self.context.user_id,
                notification.notification_id,
            )
        except TicketingError as error:
            show_error(self, error)
            return
        self.refresh()
