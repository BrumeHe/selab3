class TicketingError(Exception):
    pass


class ValidationError(TicketingError):
    pass


class AuthenticationError(TicketingError):
    pass


class PermissionDeniedError(TicketingError):
    pass


class NotFoundError(TicketingError):
    pass


class ConflictError(TicketingError):
    pass
