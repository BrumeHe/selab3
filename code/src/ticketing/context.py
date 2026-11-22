from ticketing.database import Database
from ticketing.errors import AuthenticationError
from ticketing.models.entities import User
from ticketing.services.admin import AdminService
from ticketing.services.applications import OrganizerApplicationService
from ticketing.services.auth import AuthService
from ticketing.services.check_in import CheckInService
from ticketing.services.events import CategoryService, EventService
from ticketing.services.registrations import RegistrationService
from ticketing.services.statistics import StatisticsService
from ticketing.services.support import NotificationService


class ApplicationContext:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.auth = AuthService(database)
        self.applications = OrganizerApplicationService(database)
        self.events = EventService(database)
        self.categories = CategoryService(database)
        self.registrations = RegistrationService(database)
        self.check_in = CheckInService(database)
        self.notifications = NotificationService(database)
        self.statistics = StatisticsService(database)
        self.admin = AdminService(database, self.events)
        self.current_user: User | None = None

    @property
    def user_id(self) -> int:
        if self.current_user is None or self.current_user.user_id is None:
            raise AuthenticationError("请先登录")
        return self.current_user.user_id

    def close(self) -> None:
        self.database.close()
