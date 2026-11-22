from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QVBoxLayout, QWidget

from ticketing.bootstrap import initialize_application
from ticketing.database import Database


class TicketingApp(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("活动票务与报名系统")
        self.resize(960, 640)
        self.setMinimumSize(800, 600)
        self._build_widgets()

    def _build_widgets(self) -> None:
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.addStretch()

        title = QLabel("活动票务与报名系统")
        title_font = title.font()
        title_font.setPointSize(24)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        status = QLabel("项目已启动，业务功能将在后续步骤中实现。")
        status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(status)
        layout.addStretch()
        self.setCentralWidget(container)


def main() -> int:
    database = Database()
    initialize_application(database)
    app = QApplication([])
    window = TicketingApp()
    window.show()
    try:
        return app.exec()
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main())
