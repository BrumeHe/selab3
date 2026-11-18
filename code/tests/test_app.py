import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ticketing.app import TicketingApp


def test_main_window_has_expected_title_and_content() -> None:
    app = QApplication.instance() or QApplication([])
    window = TicketingApp()

    assert window.windowTitle() == "活动票务与报名系统"
    assert window.centralWidget() is not None

    window.close()
    app.quit()
