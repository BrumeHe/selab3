CREATE TABLE IF NOT EXISTS roles (
    name TEXT PRIMARY KEY,
    CHECK (name IN ('PARTICIPANT', 'ORGANIZER', 'CHECK_IN_STAFF', 'ADMIN'))
);

INSERT OR IGNORE INTO roles (name) VALUES
    ('PARTICIPANT'),
    ('ORGANIZER'),
    ('CHECK_IN_STAFF'),
    ('ADMIN');

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL COLLATE NOCASE UNIQUE,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    account_status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (account_status IN ('ACTIVE', 'DISABLED'))
);

CREATE TABLE IF NOT EXISTS user_roles (
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    PRIMARY KEY (user_id, role),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (role) REFERENCES roles(name)
);

CREATE TABLE IF NOT EXISTS organizer_applications (
    application_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    material TEXT NOT NULL,
    status TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewer_id INTEGER,
    review_comment TEXT,
    CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (reviewer_id) REFERENCES users(user_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS one_pending_application_per_user
ON organizer_applications(user_id)
WHERE status = 'PENDING';

CREATE TABLE IF NOT EXISTS categories (
    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE,
    enabled INTEGER NOT NULL DEFAULT 1,
    CHECK (enabled IN (0, 1))
);

CREATE UNIQUE INDEX IF NOT EXISTS one_enabled_category_name
ON categories(name)
WHERE enabled = 1;

CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    organizer_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    location TEXT NOT NULL,
    registration_deadline TEXT NOT NULL,
    description TEXT NOT NULL,
    contact TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    review_comment TEXT,
    CHECK (start_time < end_time),
    CHECK (registration_deadline <= start_time),
    CHECK (status IN (
        'DRAFT', 'PENDING_REVIEW', 'PUBLISHED',
        'REJECTED', 'CANCELLED', 'ENDED'
    )),
    FOREIGN KEY (organizer_id) REFERENCES users(user_id),
    FOREIGN KEY (category_id) REFERENCES categories(category_id)
);

CREATE INDEX IF NOT EXISTS events_organizer ON events(organizer_id);
CREATE INDEX IF NOT EXISTS events_status_end_time ON events(status, end_time);

CREATE TABLE IF NOT EXISTS ticket_types (
    ticket_type_id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL,
    name TEXT NOT NULL COLLATE NOCASE,
    capacity INTEGER NOT NULL,
    registered_count INTEGER NOT NULL DEFAULT 0,
    CHECK (capacity > 0),
    CHECK (registered_count >= 0),
    CHECK (registered_count <= capacity),
    UNIQUE (event_id, name),
    FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS event_staff (
    event_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (event_id, user_id),
    FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS registrations (
    registration_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    event_id INTEGER NOT NULL,
    ticket_type_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    queue_position INTEGER,
    registered_at TEXT NOT NULL,
    checked_in_at TEXT,
    CHECK (status IN (
        'CONFIRMED', 'WAITLISTED', 'CANCELLED', 'CHECKED_IN', 'ABSENT'
    )),
    CHECK (status <> 'WAITLISTED' OR queue_position IS NOT NULL),
    FOREIGN KEY (user_id) REFERENCES users(user_id),
    FOREIGN KEY (event_id) REFERENCES events(event_id),
    FOREIGN KEY (ticket_type_id) REFERENCES ticket_types(ticket_type_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS one_active_registration_per_event
ON registrations(user_id, event_id)
WHERE status IN ('CONFIRMED', 'WAITLISTED');

CREATE INDEX IF NOT EXISTS registrations_ticket_status
ON registrations(ticket_type_id, status);

CREATE INDEX IF NOT EXISTS registrations_waitlist_order
ON registrations(ticket_type_id, queue_position)
WHERE status = 'WAITLISTED';

CREATE TABLE IF NOT EXISTS check_in_tickets (
    ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
    registration_id INTEGER NOT NULL UNIQUE,
    generated_at TEXT NOT NULL,
    redeemed_at TEXT,
    FOREIGN KEY (registration_id) REFERENCES registrations(registration_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    content TEXT NOT NULL,
    event_key TEXT,
    read_status INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    CHECK (type IN (
        'ORGANIZER_APPLICATION', 'EVENT_REVIEW', 'REGISTRATION_PROMOTED',
        'EVENT_CANCELLED', 'GENERAL'
    )),
    CHECK (read_status IN (0, 1)),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE INDEX IF NOT EXISTS notifications_user_read
ON notifications(user_id, read_status, created_at);

CREATE TABLE IF NOT EXISTS audit_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT,
    result TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (result IN ('SUCCESS', 'FAILURE')),
    FOREIGN KEY (actor_id) REFERENCES users(user_id)
);

CREATE INDEX IF NOT EXISTS audit_logs_created_at ON audit_logs(created_at);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

PRAGMA user_version = 1;
