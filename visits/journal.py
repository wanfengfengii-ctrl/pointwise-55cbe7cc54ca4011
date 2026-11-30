from dataclasses import astuple, dataclass


VISIT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS visit_progress (
    card_id TEXT PRIMARY KEY REFERENCES paper_cards(card_id),
    position TEXT NOT NULL,
    seq INTEGER NOT NULL CHECK (seq >= 0),
    stop_cursor INTEGER NOT NULL CHECK (stop_cursor >= 0)
);
CREATE TABLE IF NOT EXISTS visit_steps (
    card_id TEXT NOT NULL REFERENCES paper_cards(card_id),
    seq INTEGER NOT NULL CHECK (seq > 0),
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    stop_cursor INTEGER NOT NULL CHECK (stop_cursor >= 0),
    PRIMARY KEY (card_id, seq)
);
'''


@dataclass(frozen=True)
class VisitProgress:
    card_id: str
    position: str
    seq: int
    stop_cursor: int


@dataclass(frozen=True)
class VisitStep:
    card_id: str
    seq: int
    source: str
    target: str
    stop_cursor: int


def read_progress(connection, card_id):
    row = connection.execute(
        'SELECT card_id, position, seq, stop_cursor FROM visit_progress WHERE card_id = ?',
        (card_id,),
    ).fetchone()
    if row is None:
        return None
    return VisitProgress(**dict(row))


def store_progress(connection, progress):
    connection.execute(
        '''INSERT INTO visit_progress (card_id, position, seq, stop_cursor) VALUES (?, ?, ?, ?)
           ON CONFLICT(card_id) DO UPDATE SET position = excluded.position,
               seq = excluded.seq, stop_cursor = excluded.stop_cursor''',
        astuple(progress),
    )


def append_step(connection, step):
    connection.execute(
        '''INSERT INTO visit_steps (card_id, seq, source, target, stop_cursor)
           VALUES (?, ?, ?, ?, ?)''',
        astuple(step),
    )


def read_steps(connection, card_id):
    rows = connection.execute(
        '''SELECT card_id, seq, source, target, stop_cursor FROM visit_steps
           WHERE card_id = ? ORDER BY seq''',
        (card_id,),
    )
    return tuple(VisitStep(**dict(row)) for row in rows)
