from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ticketing.ui.theme import (
    BACKGROUND,
    BORDER,
    CARD,
)


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(18, 16, 18, 16)
        self.layout.setSpacing(12)


class StatusBadge(QLabel):
    def __init__(self, text: str, tone: str = "neutral") -> None:
        super().__init__(text)
        self.setObjectName("statusBadge")
        self.setProperty("tone", tone)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(
            self.sizePolicy().horizontalPolicy().Minimum,
            self.sizePolicy().verticalPolicy().Fixed,
        )


class MetricCard(Card):
    def __init__(self, title: str, value: str, detail: str = "") -> None:
        super().__init__()
        title_label = QLabel(title)
        title_label.setObjectName("muted")
        value_label = QLabel(value)
        value_label.setStyleSheet("font-size: 28px; font-weight: 700;")
        self.layout.addWidget(title_label)
        self.layout.addWidget(value_label)
        if detail:
            detail_label = QLabel(detail)
            detail_label.setObjectName("muted")
            self.layout.addWidget(detail_label)


class TicketCard(QFrame):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        notch_color: str = BACKGROUND,
    ) -> None:
        super().__init__(parent)
        self.notch_color = notch_color
        self.setMinimumHeight(190)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        self.footer = QHBoxLayout()
        self.footer.setSpacing(10)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(0)
        layout.addLayout(self.body)
        layout.addStretch()
        layout.addSpacing(20)
        layout.addLayout(self.footer)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        painter.fillPath(path, QColor(CARD))
        painter.setPen(QPen(QColor(BORDER), 1))
        painter.drawPath(path)

        separator_y = self.height() - 58
        painter.setPen(QPen(QColor("#C9D4D0"), 1, Qt.PenStyle.DashLine))
        painter.drawLine(18, separator_y, self.width() - 18, separator_y)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.notch_color))
        painter.drawEllipse(-8, separator_y - 8, 16, 16)
        painter.drawEllipse(self.width() - 8, separator_y - 8, 16, 16)
        painter.end()
        event.accept()


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "") -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        layout.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setObjectName("muted")
            layout.addWidget(subtitle_label)


def make_text_label(text: str, *, muted: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    if muted:
        label.setObjectName("muted")
    return label
