BEGIN IMMEDIATE;

CREATE TABLE event_sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    location TEXT NOT NULL,
    registration_deadline TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'SCHEDULED',
    CHECK (start_time < end_time),
    CHECK (registration_deadline <= start_time),
    CHECK (status IN ('SCHEDULED', 'CANCELLED', 'ENDED')),
    UNIQUE (event_id, name),
    FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE
);

INSERT INTO event_sessions (
    event_id, name, start_time, end_time, location, registration_deadline, status
)
SELECT
    event_id,
    '默认场次',
    start_time,
    end_time,
    location,
    registration_deadline,
    CASE status
        WHEN 'CANCELLED' THEN 'CANCELLED'
        WHEN 'ENDED' THEN 'ENDED'
        ELSE 'SCHEDULED'
    END
FROM events;

CREATE INDEX sessions_event_time ON event_sessions(event_id, start_time);

CREATE TABLE ticket_types_new (
    ticket_type_id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL,
    session_id INTEGER NOT NULL,
    name TEXT NOT NULL COLLATE NOCASE,
    capacity INTEGER NOT NULL,
    registered_count INTEGER NOT NULL DEFAULT 0,
    CHECK (capacity > 0),
    CHECK (registered_count >= 0),
    CHECK (registered_count <= capacity),
    UNIQUE (session_id, name),
    FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE,
    FOREIGN KEY (session_id) REFERENCES event_sessions(session_id) ON DELETE CASCADE
);

INSERT INTO ticket_types_new (
    ticket_type_id, event_id, session_id, name, capacity, registered_count
)
SELECT t.ticket_type_id, t.event_id, s.session_id, t.name, t.capacity, t.registered_count
FROM ticket_types AS t
JOIN event_sessions AS s ON s.event_id = t.event_id;

DROP TABLE ticket_types;
ALTER TABLE ticket_types_new RENAME TO ticket_types;

CREATE TABLE registrations_new (
    registration_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    event_id INTEGER NOT NULL,
    session_id INTEGER NOT NULL,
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
    FOREIGN KEY (session_id) REFERENCES event_sessions(session_id),
    FOREIGN KEY (ticket_type_id) REFERENCES ticket_types(ticket_type_id)
);

INSERT INTO registrations_new (
    registration_id, user_id, event_id, session_id, ticket_type_id,
    status, queue_position, registered_at, checked_in_at
)
SELECT r.registration_id, r.user_id, r.event_id, s.session_id, r.ticket_type_id,
       r.status, r.queue_position, r.registered_at, r.checked_in_at
FROM registrations AS r
JOIN event_sessions AS s ON s.event_id = r.event_id;

DROP TABLE registrations;
ALTER TABLE registrations_new RENAME TO registrations;

CREATE UNIQUE INDEX one_active_registration_per_session
ON registrations(user_id, session_id)
WHERE status IN ('CONFIRMED', 'WAITLISTED');
CREATE INDEX registrations_event ON registrations(event_id);
CREATE INDEX registrations_ticket_status ON registrations(ticket_type_id, status);
CREATE INDEX registrations_waitlist_order
ON registrations(ticket_type_id, queue_position) WHERE status = 'WAITLISTED';

CREATE TRIGGER ticket_session_event_insert
BEFORE INSERT ON ticket_types
WHEN (SELECT event_id FROM event_sessions WHERE session_id = NEW.session_id) <> NEW.event_id
BEGIN
    SELECT RAISE(ABORT, 'Ticket type session does not belong to event');
END;

CREATE TRIGGER ticket_session_event_update
BEFORE UPDATE OF session_id, event_id ON ticket_types
WHEN (SELECT event_id FROM event_sessions WHERE session_id = NEW.session_id) <> NEW.event_id
BEGIN
    SELECT RAISE(ABORT, 'Ticket type session does not belong to event');
END;

CREATE TRIGGER registration_session_insert
BEFORE INSERT ON registrations
WHEN (SELECT event_id FROM event_sessions WHERE session_id = NEW.session_id) <> NEW.event_id
   OR (SELECT session_id FROM ticket_types WHERE ticket_type_id = NEW.ticket_type_id) <> NEW.session_id
BEGIN
    SELECT RAISE(ABORT, 'Registration session or ticket mismatch');
END;

CREATE TRIGGER registration_session_update
BEFORE UPDATE OF session_id, event_id, ticket_type_id ON registrations
WHEN (SELECT event_id FROM event_sessions WHERE session_id = NEW.session_id) <> NEW.event_id
   OR (SELECT session_id FROM ticket_types WHERE ticket_type_id = NEW.ticket_type_id) <> NEW.session_id
BEGIN
    SELECT RAISE(ABORT, 'Registration session or ticket mismatch');
END;

PRAGMA user_version = 2;
COMMIT;
