from PySide6.QtWidgets import QApplication

from ticketing.bootstrap import initialize_application
from ticketing.context import ApplicationContext
from ticketing.database import Database
from ticketing.ui.main_window import MainWindow
from ticketing.ui.theme import apply_theme


class TicketingApp(MainWindow):
    pass


def main() -> int:
    database = Database()
    initialize_application(database)
    context = ApplicationContext(database)
    app = QApplication([])
    apply_theme(app)
    window = TicketingApp(context)
    window.show()
    try:
        return app.exec()
    finally:
        context.close()


if __name__ == "__main__":
    raise SystemExit(main())
