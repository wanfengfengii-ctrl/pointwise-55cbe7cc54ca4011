"""Persistent records shared by the gallery and a trial turnout's junction desk."""
import json
from dataclasses import dataclass

from layout.nodes import require_node_id


# The whole service publishes exactly one policy.  ``honor_preparation`` waits
# for every unused old-direction preparation to be started or abandoned before
# a flip may complete; ``expire_preparation`` lets the flip retire them instead.
DEFAULT_POLICY = 'honor_preparation'
POLICIES = ('honor_preparation', 'expire_preparation')
_policy = DEFAULT_POLICY


def configure_policy(value):
    global _policy
    if value not in POLICIES:
        raise ValueError(f'policy must be one of {", ".join(POLICIES)}')
    _policy = value
    return _policy


def current_policy():
    return _policy


SETTINGS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS service_settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
'''


def establish_policy(connection, preferred=DEFAULT_POLICY):
    """Read the one policy this venue publishes, seeding it on first use."""
    if preferred not in POLICIES:
        raise ValueError(f'policy must be one of {", ".join(POLICIES)}')
    connection.execute(
        'INSERT OR IGNORE INTO service_settings (name, value) VALUES (?, ?)',
        ('policy', preferred),
    )
    row = connection.execute(
        'SELECT value FROM service_settings WHERE name = ?', ('policy',),
    ).fetchone()
    return configure_policy(row['value'])


TURNOUT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS turnout_issues (
    session_id INTEGER PRIMARY KEY REFERENCES open_sessions(session_id),
    snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turnout_installs (
    session_id INTEGER PRIMARY KEY REFERENCES open_sessions(session_id),
    snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS junction_tickets (
    ticket_id TEXT PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES open_sessions(session_id),
    card_id TEXT NOT NULL REFERENCES paper_cards(card_id),
    arrival_seq INTEGER NOT NULL CHECK (arrival_seq > 0),
    direction TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('prepared', 'started', 'abandoned', 'expired')),
    start_next TEXT
);
CREATE TABLE IF NOT EXISTS junction_flips (
    session_id INTEGER PRIMARY KEY REFERENCES open_sessions(session_id),
    request_id TEXT NOT NULL UNIQUE,
    next TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS junction_dispatches (
    start_id TEXT PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES open_sessions(session_id),
    card_id TEXT NOT NULL REFERENCES paper_cards(card_id),
    arrival_seq INTEGER NOT NULL CHECK (arrival_seq > 0),
    target TEXT NOT NULL,
    payload TEXT NOT NULL
);
'''


class JunctionConflict(RuntimeError):
    pass


class JunctionPending(RuntimeError):
    """The desk cannot complete the request yet; retry the same request later."""

    def __init__(self, payload):
        super().__init__('junction operation is still pending')
        self.payload = payload


class UnknownTicket(LookupError):
    pass


@dataclass(frozen=True)
class JunctionVisit:
    session_id: int
    card_id: str
    seq: int

    def to_payload(self):
        return {'session_id': self.session_id, 'card_id': self.card_id, 'seq': self.seq}

    @classmethod
    def from_payload(cls, payload):
        if not isinstance(payload, dict):
            raise ValueError('junction_visit must be an object')
        session_id = payload.get('session_id')
        if type(session_id) is not int or session_id <= 0:
            raise ValueError('junction_visit.session_id must be a positive integer')
        seq = payload.get('seq')
        if type(seq) is not int or seq <= 0:
            raise ValueError('junction_visit.seq must be a positive integer')
        return cls(session_id, require_node_id(payload.get('card_id'), 'card_id'), seq)


@dataclass(frozen=True)
class TurnoutDetail:
    session_id: int
    sign_id: str
    junction: str
    initial: str
    alternate: str
    merge: str

    def to_payload(self):
        return {
            'session_id': self.session_id,
            'sign_id': self.sign_id,
            'junction': self.junction,
            'initial': self.initial,
            'alternate': self.alternate,
            'merge': self.merge,
        }

    @classmethod
    def from_payload(cls, payload):
        if not isinstance(payload, dict):
            raise ValueError('turnout must be an object')
        session_id = payload.get('session_id')
        if type(session_id) is not int or session_id <= 0:
            raise ValueError('turnout.session_id must be a positive integer')
        return cls(
            session_id,
            require_node_id(payload.get('sign_id'), 'turnout.sign_id'),
            require_node_id(payload.get('junction'), 'turnout.junction'),
            require_node_id(payload.get('initial'), 'turnout.initial'),
            require_node_id(payload.get('alternate'), 'turnout.alternate'),
            require_node_id(payload.get('merge'), 'turnout.merge'),
        )


@dataclass(frozen=True)
class Ticket:
    ticket_id: str
    session_id: int
    card_id: str
    arrival_seq: int
    direction: str
    status: str
    start_next: str | None

    def visit(self):
        return JunctionVisit(self.session_id, self.card_id, self.arrival_seq)

    def started_payload(self):
        return {'start_id': self.ticket_id, 'junction_visit': self.visit().to_payload(),
                'next': self.start_next}


@dataclass(frozen=True)
class Dispatch:
    start_id: str
    session_id: int
    card_id: str
    arrival_seq: int
    target: str
    payload: dict


def _read_detail(connection, table, session_id):
    row = connection.execute(
        f'SELECT snapshot FROM {table} WHERE session_id = ?', (session_id,),
    ).fetchone()
    return None if row is None else TurnoutDetail(**json.loads(row['snapshot']))


def _store_detail(connection, table, detail):
    connection.execute(
        f'INSERT INTO {table} (session_id, snapshot) VALUES (?, ?)',
        (detail.session_id, json.dumps(detail.to_payload(), ensure_ascii=False)),
    )


def read_issue(connection, session_id):
    return _read_detail(connection, 'turnout_issues', session_id)


def store_issue(connection, detail):
    _store_detail(connection, 'turnout_issues', detail)


def read_install(connection, session_id):
    return _read_detail(connection, 'turnout_installs', session_id)


def store_install(connection, detail):
    _store_detail(connection, 'turnout_installs', detail)


def read_flip(connection, session_id):
    row = connection.execute(
        'SELECT request_id, next FROM junction_flips WHERE session_id = ?', (session_id,),
    ).fetchone()
    return None if row is None else (row['request_id'], row['next'])


def find_flip_by_request(connection, request_id):
    row = connection.execute(
        'SELECT session_id FROM junction_flips WHERE request_id = ?', (request_id,),
    ).fetchone()
    return None if row is None else row['session_id']


def store_flip(connection, session_id, request_id, target):
    connection.execute(
        'INSERT INTO junction_flips (session_id, request_id, next) VALUES (?, ?, ?)',
        (session_id, request_id, target),
    )


def _ticket(row):
    if row is None:
        return None
    return Ticket(row['ticket_id'], row['session_id'], row['card_id'], row['arrival_seq'],
                  row['direction'], row['status'], row['start_next'])


_TICKET_COLUMNS = 'ticket_id, session_id, card_id, arrival_seq, direction, status, start_next'


def read_ticket(connection, ticket_id):
    return _ticket(connection.execute(
        f'SELECT {_TICKET_COLUMNS} FROM junction_tickets WHERE ticket_id = ?',
        (ticket_id,),
    ).fetchone())


def store_ticket(connection, ticket):
    connection.execute(
        '''INSERT INTO junction_tickets (ticket_id, session_id, card_id, arrival_seq,
                                         direction, status, start_next)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (ticket.ticket_id, ticket.session_id, ticket.card_id, ticket.arrival_seq,
         ticket.direction, ticket.status, ticket.start_next),
    )


def set_ticket_status(connection, ticket_id, status, start_next):
    connection.execute(
        'UPDATE junction_tickets SET status = ?, start_next = ? WHERE ticket_id = ?',
        (status, start_next, ticket_id),
    )


def arrival_tickets(connection, session_id, card_id, arrival_seq):
    rows = connection.execute(
        f'SELECT {_TICKET_COLUMNS} FROM junction_tickets '
        'WHERE session_id = ? AND card_id = ? AND arrival_seq = ?',
        (session_id, card_id, arrival_seq),
    )
    return tuple(_ticket(row) for row in rows)


def unstarted_tickets(connection, session_id):
    rows = connection.execute(
        '''SELECT ticket_id FROM junction_tickets
           WHERE session_id = ? AND status = 'prepared' ''',
        (session_id,),
    )
    return tuple(row['ticket_id'] for row in rows)


def expire_unstarted(connection, session_id):
    connection.execute(
        '''UPDATE junction_tickets SET status = 'expired'
           WHERE session_id = ? AND status = 'prepared' ''',
        (session_id,),
    )


def read_dispatch(connection, start_id):
    row = connection.execute(
        '''SELECT start_id, session_id, card_id, arrival_seq, target, payload
           FROM junction_dispatches WHERE start_id = ?''',
        (start_id,),
    ).fetchone()
    if row is None:
        return None
    return Dispatch(row['start_id'], row['session_id'], row['card_id'], row['arrival_seq'],
                    row['target'], json.loads(row['payload']))


def store_dispatch(connection, dispatch):
    connection.execute(
        '''INSERT INTO junction_dispatches (start_id, session_id, card_id, arrival_seq,
                                            target, payload)
           VALUES (?, ?, ?, ?, ?, ?)''',
        (dispatch.start_id, dispatch.session_id, dispatch.card_id, dispatch.arrival_seq,
         dispatch.target, json.dumps(dispatch.payload, ensure_ascii=False, sort_keys=True)),
    )
