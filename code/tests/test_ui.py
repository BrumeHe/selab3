from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtWidgets import QApplication

from ticketing.bootstrap import initialize_application
from ticketing.context import ApplicationContext
from ticketing.database import Database
from ticketing.models.entities import User
from ticketing.models.enums import AccountStatus, Role
from ticketing.repositories.users import UserRepository
from ticketing.services.events import EventInput, TicketTypeInput
from ticketing.ui.organizer import EventEditorDialog
from ticketing.ui.participant import BrowseEventsPage, MyRegistrationsPage
from ticketing.ui.staff import StaffPage


def create_user(
    context: ApplicationContext,
    suffix: str,
    roles: tuple[Role, ...],
) -> User:
    return UserRepository(context.database).create(
        User(
            student_id=f"ui-{suffix}",
            username=f"ui-{suffix}",
            password_hash="hash",
            name=f"UI {suffix}",
            account_status=AccountStatus.ACTIVE,
            created_at=datetime.now(UTC),
            roles=roles,
        )
    )


def publish_event(context: ApplicationContext, organizer: User):
    admin = context.auth.login("admin", "Admin123!")
    category = context.categories.list_all(enabled_only=True)[0]
    now = datetime.now(UTC)
    event = context.events.create_event(
        organizer.user_id,
        EventInput(
            category_id=category.category_id,
            title="UI Test Event",
            start_time=now + timedelta(days=2),
            end_time=now + timedelta(days=2, hours=2),
            location="UI Lab",
            registration_deadline=now + timedelta(days=1),
            description="Created for UI verification",
            contact="ui@example.com",
            ticket_types=(TicketTypeInput("Standard", 3),),
        ),
    )
    context.events.submit_for_review(organizer.user_id, event.event_id)
    return context.events.review_event(
        admin.user_id,
        event.event_id,
        approve=True,
        comment="Approved",
    )


def test_participant_browse_register_and_dynamic_code(
    qapp: QApplication,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    initialize_application(database)
    context = ApplicationContext(database)
    organizer = create_user(
        context,
        "organizer",
        (Role.PARTICIPANT, Role.ORGANIZER),
    )
    participant = create_user(context, "participant", (Role.PARTICIPANT,))
    event = publish_event(context, organizer)
    context.current_user = participant
    monkeypatch.setattr("ticketing.ui.participant.show_info", lambda *_: None)

    from ticketing.ui.ticket_dialog import DynamicTicketDialog

    browse = BrowseEventsPage(context)
    assert len(browse.cards) == 1
    assert browse.cards[0].ticket_selector.count() == 1

    browse._register(browse.cards[0])

    registrations = context.registrations.list_for_user(participant.user_id)
    assert len(registrations) == 1
    assert registrations[0].event_id == event.event_id
    my_registrations = MyRegistrationsPage(context)
    assert len(my_registrations.cards) == 1
    ticket_dialog = DynamicTicketDialog(context, registrations[0])
    assert ticket_dialog.code_display.text().count(".") == 2
    assert ticket_dialog.ticket_card.notch_color == "#095346"

    ticket_dialog.close()
    my_registrations.close()
    browse.close()


def test_event_editor_saves_real_event(
    qapp: QApplication,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    initialize_application(database)
    context = ApplicationContext(database)
    organizer = create_user(context, "editor", (Role.ORGANIZER,))
    context.current_user = organizer
    monkeypatch.setattr("ticketing.ui.organizer.show_info", lambda *_: None)
    dialog = EventEditorDialog(context)
    dialog.title.setText("Editor Event")
    dialog.location.setText("Room 202")
    dialog.contact.setText("editor@example.com")
    dialog.description.setPlainText("Editor description")

    dialog._save()

    events = context.events.list_own(organizer.user_id)
    assert len(events) == 1
    assert events[0].title == "Editor Event"
    assert len(context.events.list_ticket_types(events[0].event_id)) == 1
    dialog.close()


def test_staff_page_lists_assigned_event(
    qapp: QApplication,
    database: Database,
) -> None:
    initialize_application(database)
    context = ApplicationContext(database)
    organizer = create_user(context, "organizer", (Role.ORGANIZER,))
    staff = create_user(context, "staff", (Role.PARTICIPANT,))
    event = publish_event(context, organizer)
    context.events.assign_staff(organizer.user_id, event.event_id, staff.user_id)
    context.current_user = staff

    page = StaffPage(context)

    assert page.table.rowCount() == 1
    assert page.table.item(0, 1).text() == "UI Test Event"
    page.close()


def test_ticket_card_and_status_badge_render(qapp: QApplication) -> None:
    from ticketing.ui.widgets import StatusBadge, TicketCard

    card = TicketCard()
    card.body.addWidget(StatusBadge("报名中", "success"))
    card.footer.addWidget(StatusBadge("剩余 86 个名额", "neutral"))
    card.resize(420, 210)
    card.show()
    qapp.processEvents()

    pixmap = card.grab()
    assert not pixmap.isNull()
    assert pixmap.width() == 420
    assert card.findChild(StatusBadge).property("tone") == "success"
    card.close()


def test_admin_split_review_pages_execute_real_reviews(
    qapp: QApplication,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ticketing.ui.admin import ApplicationReviewPage, EventReviewPage

    initialize_application(database)
    context = ApplicationContext(database)
    admin = context.auth.login("admin", "Admin123!")
    applicant = create_user(context, "applicant", (Role.PARTICIPANT,))
    organizer = create_user(context, "review-organizer", (Role.ORGANIZER,))
    application = context.applications.submit(applicant.user_id, "Club material")
    category = context.categories.list_all(enabled_only=True)[0]
    now = datetime.now(UTC)
    event = context.events.create_event(
        organizer.user_id,
        EventInput(
            category_id=category.category_id,
            title="Pending Review Event",
            start_time=now + timedelta(days=3),
            end_time=now + timedelta(days=3, hours=2),
            location="Review Hall",
            registration_deadline=now + timedelta(days=2),
            description="Review details",
            contact="review@example.com",
            ticket_types=(TicketTypeInput("Standard", 20),),
        ),
    )
    context.events.submit_for_review(organizer.user_id, event.event_id)
    context.current_user = admin
    monkeypatch.setattr("ticketing.ui.admin.show_info", lambda *_: None)

    applications = ApplicationReviewPage(context)
    assert applications.table.rowCount() == 1
    assert "Club material" in applications.detail.toPlainText()
    applications.comment.setPlainText("Qualified")
    applications._review(True)
    assert (
        context.applications.applications.get_by_id(
            application.application_id
        ).status.value
        == "APPROVED"
    )

    events = EventReviewPage(context)
    assert events.table.rowCount() == 1
    assert events.detail_title.text() == "Pending Review Event"
    events.comment.setPlainText("Incomplete information")
    events._review(False)
    assert context.events.get_event(event.event_id).status.value == "REJECTED"

    events.close()
    applications.close()


def test_multi_session_editor_participant_selector_and_admin_take_down(
    qapp: QApplication,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ticketing.ui.admin import PublishedEventAdminPage

    initialize_application(database)
    context = ApplicationContext(database)
    admin = context.auth.login("admin", "Admin123!")
    organizer = create_user(context, "multi-editor", (Role.ORGANIZER,))
    participant = create_user(context, "multi-participant", (Role.PARTICIPANT,))
    context.current_user = organizer
    monkeypatch.setattr("ticketing.ui.organizer.show_info", lambda *_: None)

    editor = EventEditorDialog(context)
    editor.title.setText("Multi-session UI Event")
    editor.contact.setText("multi@example.com")
    editor.description.setPlainText("Two sessions")
    editor.session_editors[0].name.setText("Morning")
    editor.session_editors[0].location.setText("Main Hall")
    editor._add_session()
    editor.session_editors[1].name.setText("Evening")
    editor.session_editors[1].location.setText("Second Hall")
    editor._save()

    event = context.events.list_own(organizer.user_id)[0]
    sessions = context.events.list_sessions(event.event_id)
    assert [session.name for session in sessions] == ["Morning", "Evening"]
    assert all(
        len(context.events.list_ticket_types_for_session(session.session_id)) == 1
        for session in sessions
    )
    context.events.submit_for_review(organizer.user_id, event.event_id)
    context.events.review_event(
        admin.user_id,
        event.event_id,
        approve=True,
        comment="Approved",
    )

    context.current_user = participant
    browse = BrowseEventsPage(context)
    assert len(browse.cards) == 1
    assert browse.cards[0].session_selector.count() == 2
    browse.close()

    context.current_user = admin
    monkeypatch.setattr("ticketing.ui.admin.show_info", lambda *_: None)
    monkeypatch.setattr(
        "ticketing.ui.admin.QInputDialog.getMultiLineText",
        lambda *_: ("Policy violation", True),
    )
    published = PublishedEventAdminPage(context)
    assert published.table.rowCount() == 1
    published._take_down()
    assert context.events.get_event(event.event_id).status.value == "CANCELLED"
    published.close()
    editor.close()


def test_category_status_badge_is_not_clipped(
    qapp: QApplication,
    database: Database,
) -> None:
    from ticketing.ui.admin import CategoryAdminPage

    initialize_application(database)
    context = ApplicationContext(database)
    context.current_user = context.auth.login("admin", "Admin123!")
    page = CategoryAdminPage(context)
    page.show()
    qapp.processEvents()

    badge = page.table.cellWidget(0, 2)
    assert badge.text() == "启用"
    assert badge.height() >= badge.sizeHint().height()
    page.close()
